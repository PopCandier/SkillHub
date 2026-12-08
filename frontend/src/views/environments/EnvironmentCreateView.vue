<script setup lang="ts">
import type { Component } from 'vue'
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  BoxesIcon,
  BoxIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronUpIcon,
  CodeIcon,
  CopyIcon,
  DownloadIcon,
  FileJsonIcon,
  PackageIcon,
  RefreshCwIcon,
  ScanSearchIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import PathField from '@/components/common/PathField.vue'
import { useCatalogStore } from '@/stores/catalog'
import {
  ENVIRONMENT_STATUS_META,
  ENVIRONMENT_TYPE_LABEL,
  type EnvironmentStatus,
  type EnvironmentType,
} from '@/types'
import { cn, copyText, downloadText, prettyJson } from '@/lib/utils'
import { scanCondaEnvs, detectEnvironment, writeConfig } from '@/lib/host-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const catalog = useCatalogStore()

/* ───────────────────────── 步骤 ───────────────────────── */

const STEPS = [
  { value: 1, label: '选择类型' },
  { value: 2, label: '填写配置' },
  { value: 3, label: '环境检测' },
  { value: 4, label: '确认创建' },
]

const step = ref(1)

/* ───────────────────────── 类型选项 ───────────────────────── */

interface TypeOption {
  value: EnvironmentType
  label: string
  icon: Component
  description: string
}

const TYPE_OPTIONS: TypeOption[] = [
  {
    value: 'conda',
    label: 'Conda',
    icon: BoxesIcon,
    description: '由 conda 统一管理依赖的命名环境，适合已安装 Anaconda / Miniconda 的项目。',
  },
  {
    value: 'venv',
    label: 'Python venv',
    icon: BoxIcon,
    description: '项目私有的虚拟环境，解释器位于该环境目录下的 Scripts/python.exe。',
  },
  {
    value: 'embedded',
    label: 'Embedded Python',
    icon: PackageIcon,
    description: '随项目分发的精简解释器，通常不含完整标准库与 pip。',
  },
  {
    value: 'existing',
    label: 'Existing Python',
    icon: CodeIcon,
    description: '机器上已存在的系统级解释器，平台只连接使用、不写入内容。',
  },
]

/* ───────────────────────── 表单 ───────────────────────── */

const form = reactive({
  type: 'conda' as EnvironmentType,
  name: '',
  description: '',
  /** conda */
  condaEnvName: '',
  condaExecutable: '',
  /** 通用 */
  pythonExecutable: '',
  pythonVersion: '',
  path: '',
  /** embedded */
  hasStdLib: true,
  hasPip: false,
})

const errors = reactive<Record<string, string>>({})

function clearErrors() {
  for (const key of Object.keys(errors)) delete errors[key]
}

function validateStep2(): boolean {
  clearErrors()
  const name = form.name.trim()
  if (!name) errors.name = '请填写显示名称'
  else if (catalog.environments.some((e) => e.name === name)) errors.name = '显示名称已存在，不可重名'
  if (!form.pythonExecutable.trim()) errors.pythonExecutable = '请点击浏览选择 Python 可执行文件'

  if (form.type === 'conda') {
    if (!form.condaEnvName.trim()) errors.condaEnvName = '请填写 conda 环境名'
    if (!form.condaExecutable.trim()) errors.condaExecutable = '请点击浏览选择 conda 可执行文件'
    if (!form.path.trim()) errors.path = '请点击浏览选择环境目录'
  } else if (form.type === 'venv') {
    if (!form.path.trim()) errors.path = '请点击浏览选择虚拟环境目录'
  } else if (form.type === 'embedded') {
    if (!form.path.trim()) errors.path = '请点击浏览选择发行版目录'
  } else if (!form.pythonVersion.trim()) {
    errors.pythonVersion = '请填写 Python 版本，如 3.10.9'
  } else if (!/^\d+\.\d+(\.\d+)?$/.test(form.pythonVersion.trim())) {
    errors.pythonVersion = '版本格式应为 x.y.z，如 3.10.9'
  }

  return Object.keys(errors).length === 0
}

function setStdLib(value: boolean | 'indeterminate') {
  form.hasStdLib = value === true
}

function setPip(value: boolean | 'indeterminate') {
  form.hasPip = value === true
}

/* ───────────────────────── 环境检测（真实执行） ───────────────────────── */

interface DetectionItem {
  label: string
  ok: boolean
  detail: string
}

interface DetectionResult {
  pythonVersion: string
  pythonExecutable: string
  path: string
  status: EnvironmentStatus
  items: DetectionItem[]
  /** 真实读到的包清单，创建时写入 Environment */
  packages: { name: string; version: string; installed: boolean }[]
  packageCount: number
  durationMs: number
}

const detecting = ref(false)
const detection = ref<DetectionResult | null>(null)

watch(
  () => form.type,
  () => {
    detection.value = null
    condaCandidates.value = []
    candidatesCollapsed.value = false
  },
)

function dirnameOf(p: string): string {
  const idx = Math.max(p.lastIndexOf('/'), p.lastIndexOf('\\'))
  return idx > 0 ? p.slice(0, idx) : p
}

async function runDetect() {
  if (detecting.value) return

  const pythonExecutable = form.pythonExecutable.trim()
  if (!pythonExecutable) {
    toast.error('请先填写 Python 可执行文件路径')
    return
  }

  detecting.value = true
  detection.value = null

  const result = await detectEnvironment(pythonExecutable)

  if (result === null) {
    detecting.value = false
    toast.error('检测失败', { description: 'Host API 不可用，请确认 dev server 已启动。' })
    return
  }

  if (!result.ok) {
    detecting.value = false
    detection.value = {
      pythonVersion: '—',
      pythonExecutable,
      path: dirnameOf(pythonExecutable),
      status: 'error',
      packages: [],
      packageCount: 0,
      durationMs: result.durationMs ?? 0,
      items: [
        { label: '解释器可执行', ok: false, detail: result.error ?? '无法启动该解释器' },
        { label: 'Python 版本', ok: false, detail: '未获取到版本' },
        { label: '标准库完整性', ok: false, detail: '未检测' },
        { label: 'pip 可用性', ok: false, detail: '未检测' },
        { label: '依赖清单读取', ok: false, detail: '未检测' },
      ],
    }
    toast.error('环境检测失败', { description: result.error })
    return
  }

  const items: DetectionItem[] = [
    { label: '解释器可执行', ok: true, detail: result.pythonExecutable ?? pythonExecutable },
    { label: 'Python 版本', ok: !!result.pythonVersion, detail: result.pythonVersion ?? '未知' },
    {
      label: '标准库完整性',
      ok: !!result.hasStdLib,
      detail: result.hasStdLib ? '已找到标准库目录' : '未找到标准库目录（embedded 精简发行版常见）',
    },
    {
      label: 'pip 可用性',
      ok: !!result.hasPip,
      detail: result.hasPip ? 'pip 模块可导入' : 'pip 不可用，无法安装依赖',
    },
    {
      label: '依赖清单读取',
      ok: true,
      detail: `已读取 ${result.packageCount ?? 0} 个包`,
    },
  ]

  detection.value = {
    pythonVersion: result.pythonVersion ?? form.pythonVersion.trim() ?? '—',
    pythonExecutable: result.pythonExecutable ?? pythonExecutable,
    path: result.path ?? form.path.trim() ?? dirnameOf(pythonExecutable),
    status: items.every((i) => i.ok) ? 'ok' : 'warning',
    items,
    packages: result.packages ?? [],
    packageCount: result.packageCount ?? 0,
    durationMs: result.durationMs ?? 0,
  }
  detecting.value = false

  if (detection.value.status === 'ok') {
    toast.success('环境检测完成', {
      description: `Python ${detection.value.pythonVersion} · ${detection.value.packageCount} 个包 · ${detection.value.durationMs}ms`,
    })
  } else {
    toast.warning('环境检测完成，存在告警项', { description: '请查看检测项明细后再决定是否创建。' })
  }
}

/* ───────────────────────── 步骤操作 ───────────────────────── */

function goStep(target: number) {
  if (target < step.value) step.value = target
}

function next() {
  if (step.value === 2 && !validateStep2()) return
  if (step.value === 3 && !detection.value) {
    toast.error('请先执行环境检测', { description: '未完成检测不能进入下一步。' })
    return
  }
  step.value = Math.min(STEPS.length, step.value + 1)
}

function prev() {
  step.value = Math.max(1, step.value - 1)
}

/** 放弃创建，返回 Environment 列表 */
function cancel() {
  router.push('/environments')
}

/* ───────────────────────── Conda 环境扫描（走 Host API） ───────────────────────── */

interface CondaCandidate {
  condaEnvName: string
  pythonVersion: string
  pythonExecutable: string
  path: string
  condaExecutable: string
}

const scanning = ref(false)
const condaCandidates = ref<CondaCandidate[]>([])
/** 扫描结果列表是否收起（选中某一项后自动收起，避免长列表挤压下方表单） */
const candidatesCollapsed = ref(false)

/** 调 Node 侧 Host API 真实执行 `conda env list`，失败时提示并给出可手动填写的降级路径 */
async function scanConda() {
  if (scanning.value) return
  scanning.value = true
  condaCandidates.value = []

  const envs = await scanCondaEnvs()

  if (envs === null) {
    scanning.value = false
    toast.error('扫描失败', { description: 'Host API 不可用，请确认 dev server 已启动（npm run dev）。' })
    return
  }

  if (!envs.length) {
    scanning.value = false
    toast.warning('未检测到 conda 环境', {
      description: '可能是本机未安装 miniconda/anaconda，或安装路径不在扫描范围内，可直接手动填写。',
    })
    return
  }

  condaCandidates.value = envs.map((e) => ({
    condaEnvName: e.name,
    pythonVersion: e.pythonVersion ?? '—',
    pythonExecutable: e.pythonExecutable,
    path: e.path,
    condaExecutable: e.pythonExecutable.replace(/[^/\\]+$/, '') + 'Scripts/conda.exe',
  }))
  scanning.value = false
  toast.success('扫描完成', { description: `检测到 ${condaCandidates.value.length} 个 conda 环境。` })
}

/** 选择某个扫描结果，自动填充表单并收起列表 */
function applyConda(c: CondaCandidate) {
  form.condaEnvName = c.condaEnvName
  form.condaExecutable = c.condaExecutable
  form.pythonExecutable = c.pythonExecutable
  form.path = c.path
  form.pythonVersion = c.pythonVersion
  if (!form.name.trim()) form.name = `conda · ${c.condaEnvName}`
  detection.value = null
  candidatesCollapsed.value = true
  for (const key of ['condaEnvName', 'condaExecutable', 'pythonExecutable', 'path', 'pythonVersion']) {
    delete errors[key]
  }
  toast.success('已填充环境配置', { description: `已填入「${c.condaEnvName}」，可继续执行环境检测。` })
}

/* ───────────────────────── 摘要 ───────────────────────── */

const summaryItems = computed(() => {
  const d = detection.value
  const items: { label: string; value: string; mono?: boolean }[] = [
    { label: '显示名称', value: form.name.trim() || '—' },
    { label: '类型', value: ENVIRONMENT_TYPE_LABEL[form.type] },
    { label: '描述', value: form.description.trim() || '—' },
    { label: 'Python 版本', value: d?.pythonVersion ?? '—', mono: true },
    { label: 'Python 可执行文件', value: d?.pythonExecutable || form.pythonExecutable.trim() || '—', mono: true },
    { label: '环境路径', value: d?.path || form.path.trim() || '—', mono: true },
  ]
  if (form.type === 'conda') {
    items.push({ label: 'Conda 环境名', value: form.condaEnvName.trim() || '—', mono: true })
    items.push({ label: 'conda 可执行文件', value: form.condaExecutable.trim() || '—', mono: true })
  }
  if (form.type === 'embedded') {
    items.push({ label: '标准库', value: form.hasStdLib ? '已包含' : '缺失' })
    items.push({ label: 'pip', value: form.hasPip ? '可用' : '不可用' })
  }
  return items
})

/* ───────────────────────── 配置导出（写入 config 目录） ───────────────────────── */

/** 建议落盘文件名；统一写入系统 config 目录，按功能名（environments）分隔 */
const configFileName = computed(() => `${(form.name.trim() || 'environment').replace(/\s+/g, '-')}.environment.json`)

const configJson = computed(() => {
  const d = detection.value
  const cfg: Record<string, unknown> = {
    name: form.name.trim(),
    type: form.type,
    description: form.description.trim(),
    pythonVersion: d?.pythonVersion ?? form.pythonVersion.trim(),
    pythonExecutable: d?.pythonExecutable || form.pythonExecutable.trim(),
    path: d?.path || form.path.trim(),
  }
  if (form.type === 'conda') {
    cfg.condaEnvName = form.condaEnvName.trim()
    cfg.condaExecutable = form.condaExecutable.trim()
  }
  if (form.type === 'embedded') {
    cfg.hasStdLib = form.hasStdLib
    cfg.hasPip = form.hasPip
  }
  return prettyJson(cfg)
})

async function copyConfig() {
  const ok = await copyText(configJson.value)
  if (ok) toast.success('已复制配置 JSON')
  else toast.error('复制失败', { description: '浏览器未授权剪贴板访问。' })
}

function exportConfig() {
  downloadText(configFileName.value, configJson.value)
  toast.success('已导出配置文件', {
    description: `建议放入后端 config/environments/ 目录（按功能名分隔）。`,
  })
}

const submitting = ref(false)

async function create() {
  const d = detection.value
  if (!d || submitting.value) return
  submitting.value = true

  const env = catalog.createEnvironment({
    name: form.name.trim(),
    type: form.type,
    description: form.description.trim() || `${ENVIRONMENT_TYPE_LABEL[form.type]} 环境`,
    pythonVersion: d.pythonVersion,
    pythonExecutable: d.pythonExecutable || form.pythonExecutable.trim(),
    path: d.path || dirnameOf(form.pythonExecutable.trim()),
    packages: d.packages,
    ...(form.type === 'conda'
      ? { condaEnvName: form.condaEnvName.trim(), condaExecutable: form.condaExecutable.trim() }
      : {}),
    ...(form.type === 'embedded' ? { hasStdLib: form.hasStdLib, hasPip: form.hasPip } : {}),
  })

  // 落盘到 config/environments/<id>.json（Host API 不可用时静默跳过，仅保留 store 状态）
  const persisted = await writeConfig('environments', env.id, env)

  submitting.value = false
  toast.success('Environment 创建成功', {
    description: persisted
      ? `已创建「${env.name}」（${d.packageCount} 个包）并写入 config/environments/${env.id}.json`
      : `已创建「${env.name}」（${d.packageCount} 个包；Host API 未连接，仅保存在当前会话）`,
  })
  router.push(`/environments/${env.id}`)
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader
      title="创建 Environment"
      description="登记一个 Python 环境。Environment 只描述「用什么环境」，可被多个 Adapter 共享。"
    />

    <!-- 步骤指示器 -->
    <ol class="flex flex-wrap items-center gap-1">
      <li v-for="(s, i) in STEPS" :key="s.value" class="flex items-center gap-1">
        <button
          type="button"
          :class="
            cn(
              'flex items-center gap-1.5 rounded-md px-2 py-1 text-xs transition-colors',
              step === s.value && 'bg-muted font-medium text-foreground',
              step > s.value && 'text-foreground/70 hover:bg-muted/60',
              step < s.value && 'text-muted-foreground',
            )
          "
          :disabled="s.value >= step"
          @click="goStep(s.value)"
        >
          <span
            :class="
              cn(
                'flex size-4 items-center justify-center rounded-full border text-[10px] tabular-nums',
                step > s.value && 'border-transparent bg-primary text-primary-foreground',
                step === s.value && 'border-primary text-primary',
                step < s.value && 'border-border text-muted-foreground',
              )
            "
          >
            <CheckIcon v-if="step > s.value" class="size-3" />
            <template v-else>{{ s.value }}</template>
          </span>
          {{ s.label }}
        </button>
        <span v-if="i < STEPS.length - 1" class="text-xs text-muted-foreground">/</span>
      </li>
    </ol>

    <!-- 第 1 步：选择类型 -->
    <Card v-if="step === 1">
      <CardHeader class="pb-2">
        <CardTitle>选择 Environment 类型</CardTitle>
        <CardDescription>类型决定后续需要填写的路径字段与检测方式。</CardDescription>
      </CardHeader>
      <CardContent>
        <div class="grid gap-3 sm:grid-cols-2">
          <Card
            v-for="opt in TYPE_OPTIONS"
            :key="opt.value"
            size="sm"
            :data-state="form.type === opt.value ? 'selected' : 'idle'"
            :class="
              cn(
                'cursor-pointer transition-colors hover:bg-muted/40',
                form.type === opt.value && 'ring-2 ring-primary',
              )
            "
            @click="form.type = opt.value"
          >
            <CardContent class="flex items-start gap-2">
              <span class="mt-0.5 text-muted-foreground">
                <component :is="opt.icon" />
              </span>
              <div class="min-w-0">
                <p class="text-sm font-medium">{{ opt.label }}</p>
                <p class="mt-0.5 text-xs text-muted-foreground">{{ opt.description }}</p>
              </div>
            </CardContent>
          </Card>
        </div>
      </CardContent>
    </Card>

    <!-- 第 2 步：填写配置 -->
    <Card v-else-if="step === 2">
      <CardHeader class="pb-2">
        <CardTitle>{{ ENVIRONMENT_TYPE_LABEL[form.type] }} 配置</CardTitle>
        <CardDescription>
          显示名称不可重名；路径通过右侧「浏览」选择回填。浏览器沙箱仅能获取文件/目录名，绝对路径由后端或桌面端补齐。
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div class="grid gap-3 sm:grid-cols-2">
          <!-- 显示名称：独占一行，且不可重名 -->
          <div class="grid gap-2 sm:col-span-2">
            <Label for="env-name">显示名称</Label>
            <Input id="env-name" v-model="form.name" placeholder="如 conda · comfyui" :aria-invalid="!!errors.name" />
            <p v-if="errors.name" class="text-xs text-destructive">{{ errors.name }}</p>
          </div>

          <!-- 描述：独占一行 -->
          <div class="grid gap-2 sm:col-span-2">
            <Label for="env-desc">描述</Label>
            <Textarea id="env-desc" v-model="form.description" rows="2" placeholder="可选，用于说明该环境的用途" />
          </div>

          <template v-if="form.type === 'conda'">
            <!-- 扫描本机 conda 环境，选择后自动填充 -->
            <div class="rounded-lg border border-border sm:col-span-2">
              <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <div class="min-w-0">
                  <p class="text-sm font-medium">扫描本机 conda 环境</p>
                  <p class="text-xs text-muted-foreground">
                    通过本机 Node 服务真实执行 conda 环境扫描，选择后自动填充下方表单。
                  </p>
                </div>
                <div class="flex items-center gap-2">
                  <Button
                    v-if="condaCandidates.length"
                    variant="ghost"
                    size="sm"
                    @click="candidatesCollapsed = !candidatesCollapsed"
                  >
                    <component :is="candidatesCollapsed ? ChevronDownIcon : ChevronUpIcon" />
                    {{ candidatesCollapsed ? `展开 ${condaCandidates.length} 个` : '收起列表' }}
                  </Button>
                  <Button variant="outline" size="sm" :disabled="scanning" @click="scanConda">
                    <ScanSearchIcon :class="scanning && 'animate-pulse'" />
                    {{ scanning ? '扫描中…' : '扫描环境' }}
                  </Button>
                </div>
              </div>
              <ul v-if="condaCandidates.length && !candidatesCollapsed" class="max-h-64 divide-y divide-border overflow-y-auto border-t border-border">
                <li v-for="c in condaCandidates" :key="c.condaEnvName" class="flex items-center gap-2 px-3 py-2">
                  <div class="min-w-0 flex-1">
                    <p class="text-sm font-medium">
                      {{ c.condaEnvName }}
                      <span class="ml-1 font-mono text-xs font-normal text-muted-foreground">Python {{ c.pythonVersion }}</span>
                    </p>
                    <p class="truncate font-mono text-xs text-muted-foreground">{{ c.path }}</p>
                  </div>
                  <Button size="sm" variant="ghost" @click="applyConda(c)">
                    <CheckIcon />
                    使用
                  </Button>
                </li>
              </ul>
            </div>

            <div class="grid gap-2">
              <Label for="env-conda-name">conda 环境名</Label>
              <Input
                id="env-conda-name"
                v-model="form.condaEnvName"
                placeholder="如 comfyui"
                class="font-mono"
                :aria-invalid="!!errors.condaEnvName"
              />
              <p v-if="errors.condaEnvName" class="text-xs text-destructive">{{ errors.condaEnvName }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-conda-exe">conda 可执行文件</Label>
              <PathField
                id="env-conda-exe"
                v-model="form.condaExecutable"
                mode="file"
                placeholder="选择 conda.exe"
                :aria-invalid="!!errors.condaExecutable"
              />
              <p v-if="errors.condaExecutable" class="text-xs text-destructive">{{ errors.condaExecutable }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-conda-exe-py">Python 可执行文件</Label>
              <PathField
                id="env-conda-exe-py"
                v-model="form.pythonExecutable"
                mode="file"
                placeholder="选择 python.exe"
                :aria-invalid="!!errors.pythonExecutable"
              />
              <p v-if="errors.pythonExecutable" class="text-xs text-destructive">{{ errors.pythonExecutable }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-conda-path">环境路径</Label>
              <PathField
                id="env-conda-path"
                v-model="form.path"
                mode="directory"
                placeholder="选择环境目录"
                :aria-invalid="!!errors.path"
              />
              <p v-if="errors.path" class="text-xs text-destructive">{{ errors.path }}</p>
            </div>
          </template>

          <template v-else-if="form.type === 'venv'">
            <div class="grid gap-2">
              <Label for="env-venv-path">虚拟环境路径</Label>
              <PathField
                id="env-venv-path"
                v-model="form.path"
                mode="directory"
                placeholder="选择虚拟环境目录"
                :aria-invalid="!!errors.path"
              />
              <p v-if="errors.path" class="text-xs text-destructive">{{ errors.path }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-venv-exe">Python 可执行文件</Label>
              <PathField
                id="env-venv-exe"
                v-model="form.pythonExecutable"
                mode="file"
                placeholder="选择 Scripts/python.exe"
                :aria-invalid="!!errors.pythonExecutable"
              />
              <p v-if="errors.pythonExecutable" class="text-xs text-destructive">{{ errors.pythonExecutable }}</p>
            </div>
          </template>

          <template v-else-if="form.type === 'embedded'">
            <div class="grid gap-2">
              <Label for="env-embedded-dir">发行版目录</Label>
              <PathField
                id="env-embedded-dir"
                v-model="form.path"
                mode="directory"
                placeholder="选择发行版目录"
                :aria-invalid="!!errors.path"
              />
              <p v-if="errors.path" class="text-xs text-destructive">{{ errors.path }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-embedded-exe">Python 可执行文件</Label>
              <PathField
                id="env-embedded-exe"
                v-model="form.pythonExecutable"
                mode="file"
                placeholder="选择 python.exe"
                :aria-invalid="!!errors.pythonExecutable"
              />
              <p v-if="errors.pythonExecutable" class="text-xs text-destructive">{{ errors.pythonExecutable }}</p>
            </div>

            <div class="flex flex-col gap-2 sm:col-span-2">
              <label class="flex items-center gap-2 text-sm">
                <Checkbox :model-value="form.hasStdLib" @update:model-value="setStdLib" />
                包含标准库
              </label>
              <label class="flex items-center gap-2 text-sm">
                <Checkbox :model-value="form.hasPip" @update:model-value="setPip" />
                包含 pip
              </label>
              <p class="text-xs text-muted-foreground">
                Embedded 发行版通常缺少标准库与 pip，缺失会削弱依赖检测与脚本调用能力。
              </p>
            </div>
          </template>

          <template v-else>
            <div class="grid gap-2">
              <Label for="env-existing-exe">解释器路径</Label>
              <PathField
                id="env-existing-exe"
                v-model="form.pythonExecutable"
                mode="file"
                placeholder="选择 python.exe"
                :aria-invalid="!!errors.pythonExecutable"
              />
              <p v-if="errors.pythonExecutable" class="text-xs text-destructive">{{ errors.pythonExecutable }}</p>
            </div>

            <div class="grid gap-2">
              <Label for="env-existing-version">版本</Label>
              <Input
                id="env-existing-version"
                v-model="form.pythonVersion"
                placeholder="3.10.9"
                class="font-mono"
                :aria-invalid="!!errors.pythonVersion"
              />
              <p v-if="errors.pythonVersion" class="text-xs text-destructive">{{ errors.pythonVersion }}</p>
            </div>
          </template>
        </div>
      </CardContent>
    </Card>

    <!-- 第 3 步：环境检测 -->
    <Card v-else-if="step === 3">
      <CardHeader class="flex-row items-center justify-between pb-2">
        <div>
          <CardTitle>环境检测</CardTitle>
          <CardDescription>检测解释器可执行性、标准库与 pip 可用性。</CardDescription>
        </div>
        <Badge variant="outline" class="text-[10px]">仅预览</Badge>
      </CardHeader>
      <CardContent class="flex flex-col gap-3">
        <div class="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
          <div class="min-w-0">
            <p class="text-sm">对「{{ form.name.trim() || '未命名 Environment' }}」执行检测</p>
            <p class="truncate font-mono text-xs text-muted-foreground">
              {{ form.pythonExecutable.trim() || '—' }}
            </p>
          </div>
          <Button size="sm" :disabled="detecting" @click="runDetect">
            <RefreshCwIcon :class="detecting && 'animate-spin'" />
            {{ detecting ? '检测中…' : '开始检测' }}
          </Button>
        </div>

        <p v-if="!detection && !detecting" class="text-xs text-muted-foreground">
          未检测不能进入下一步。检测会真实执行上方填写的 Python 解释器，读取版本与已安装包清单。
        </p>

        <template v-if="detection">
          <div class="flex flex-wrap items-center gap-2">
            <StatusBadge :meta="ENVIRONMENT_STATUS_META[detection.status]" />
            <span class="text-xs text-muted-foreground">Python {{ detection.pythonVersion }}</span>
            <span class="font-mono text-xs text-muted-foreground">{{ detection.path || '—' }}</span>
          </div>

          <ul class="divide-y divide-border rounded-lg border border-border">
            <li v-for="item in detection.items" :key="item.label" class="flex items-start gap-2 px-3 py-2">
              <span
                :class="
                  cn(
                    'mt-1.5 size-1.5 shrink-0 rounded-full',
                    item.ok ? 'bg-status-running' : 'bg-status-warning',
                  )
                "
              />
              <div class="min-w-0">
                <p class="text-sm">{{ item.label }}</p>
                <p class="break-all text-xs text-muted-foreground">{{ item.detail }}</p>
              </div>
              <span :class="cn('ml-auto shrink-0 text-xs', item.ok ? 'text-status-running' : 'text-status-warning')">
                {{ item.ok ? '通过' : '告警' }}
              </span>
            </li>
          </ul>
        </template>

        <div v-else-if="detecting" class="flex items-center gap-2 text-sm text-muted-foreground">
          <RefreshCwIcon class="animate-spin" />
          正在检测环境…
        </div>
      </CardContent>
    </Card>

    <!-- 第 4 步：确认创建 -->
    <Card v-else>
      <CardHeader class="pb-2">
        <CardTitle>确认创建</CardTitle>
        <CardDescription>确认无误后创建。创建后依赖列表为空，可再次执行环境检测刷新。</CardDescription>
      </CardHeader>
      <CardContent class="flex flex-col gap-3">
        <dl class="grid gap-3 sm:grid-cols-2">
          <div v-for="item in summaryItems" :key="item.label" class="flex min-w-0 flex-col gap-0.5">
            <dt class="text-xs text-muted-foreground">{{ item.label }}</dt>
            <dd :class="cn('break-all', item.mono ? 'font-mono text-xs' : 'text-sm')">{{ item.value }}</dd>
          </div>
        </dl>

        <!-- 配置文件：以 JSON 形式落盘到 config/environments/ -->
        <div class="rounded-lg border border-border">
          <div class="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
            <div class="flex items-center gap-2">
              <FileJsonIcon class="size-4 text-muted-foreground" />
              <span class="text-sm font-medium">配置文件</span>
            </div>
            <div class="flex items-center gap-1">
              <Button variant="ghost" size="sm" @click="copyConfig">
                <CopyIcon />
                复制
              </Button>
              <Button variant="outline" size="sm" @click="exportConfig">
                <DownloadIcon />
                导出 JSON
              </Button>
            </div>
          </div>
          <pre class="max-h-48 overflow-auto px-3 py-2 font-mono text-xs text-muted-foreground">{{ configJson }}</pre>
          <p class="border-t border-border px-3 py-2 text-xs text-muted-foreground">
            建议落盘为 config/environments/{{ configFileName }}；后续所有配置统一写入系统 config 目录、按功能名分隔。当前为前端导出，接入后端后由 Controller 落盘。
          </p>
        </div>

        <p class="text-xs text-muted-foreground">
          Environment 只描述「用什么 Python 环境」，多个 Adapter 可以共享同一个 Environment；具体如何启动或连接某个项目，由该项目自己的 adapter 实现决定。
        </p>
      </CardContent>
    </Card>

    <!-- 底部操作栏 -->
    <div class="flex items-center justify-between rounded-lg border border-border px-3 py-2">
      <div class="flex items-center gap-2">
        <Button variant="ghost" size="sm" @click="cancel"><ArrowLeftIcon /></Button>
        <Button variant="outline" size="sm" :disabled="step === 1" @click="prev">
          <ArrowLeftIcon />
          上一步
        </Button>
      </div>

      <span class="text-xs text-muted-foreground">第 {{ step }} / {{ STEPS.length }} 步</span>

      <Button v-if="step < STEPS.length" size="sm" @click="next">
        下一步
        <ArrowRightIcon />
      </Button>
      <Button v-else size="sm" :disabled="submitting || !detection" @click="create">
        <CheckIcon />
        创建 Environment
      </Button>
    </div>
  </div>
</template>
