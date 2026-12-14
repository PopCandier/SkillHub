<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import {
  BotIcon,
  CheckIcon,
  GaugeIcon,
  InfoIcon,
  PlugZapIcon,
  RefreshCwIcon,
  RotateCcwIcon,
  SaveIcon,
  SettingsIcon,
  ShieldCheckIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import PageHeader from '@/components/common/PageHeader.vue'
import FormSection from '@/components/common/FormSection.vue'
import SelectField from '@/components/common/SelectField.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { useSettingsStore } from '@/stores/settings'
import type { AppSettings } from '@/types'
import { clone, cn } from '@/lib/utils'
import { applyTheme } from '@/lib/theme'
import {
  backendHealth,
  deviceInfo,
  deviceToken,
  rotateDeviceToken,
  savePlatformConfig,
  systemInfo,
  type DeviceInfo,
} from '@/lib/backend-api'
import { listAgents, type AgentInfo } from '@/lib/agent-api'
import { toast } from 'vue-sonner'

const settings = useSettingsStore()
const router = useRouter()

/** 本地草稿：点「保存设置」才写回 store */
const draft = ref<AppSettings>(clone(settings.settings))

type TabKey = 'basic' | 'connection' | 'defaults' | 'agent' | 'device' | 'about'

const activeTab = ref<TabKey>('basic')

const navItems: { key: TabKey; label: string; icon: Component }[] = [
  { key: 'basic', label: '常规', icon: SettingsIcon },
  { key: 'connection', label: '连接与目录', icon: PlugZapIcon },
  { key: 'defaults', label: '运行默认值', icon: GaugeIcon },
  { key: 'agent', label: 'Agent 同步', icon: BotIcon },
  { key: 'device', label: '设备与授权', icon: ShieldCheckIcon },
  { key: 'about', label: '关于', icon: InfoIcon },
]

const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(settings.settings))

/* ─────────────── 常规 ─────────────── */

const themeOptions: { label: string; value: AppSettings['theme']; desc: string }[] = [
  { label: '浅色', value: 'light', desc: '始终使用浅色界面' },
  { label: '深色', value: 'dark', desc: '始终使用深色界面' },
  { label: '跟随系统', value: 'system', desc: '随操作系统的深浅色切换' },
]

const timeFormatOptions = [
  { label: '24 小时制（14:30）', value: '24h' },
  { label: '12 小时制（02:30 PM）', value: '12h' },
]

function pickTheme(value: AppSettings['theme']) {
  draft.value.theme = value
  applyTheme(value) // 立即预览
}

/* ─────────────── 连接与目录 ─────────────── */

const health = ref<Record<string, any> | null>(null)
const healthLoading = ref(false)

const backendOnline = computed(() => Boolean(health.value?.ok))
const origin = computed(() => (typeof window === 'undefined' ? '' : window.location.origin))
const apiBase = computed(() => `${origin.value}/api/agent/v1`)

const dirRows = computed(() => {
  const root = String(health.value?.root ?? '')
  if (!root) return []
  return [
    { label: '工作区根目录', value: root },
    { label: 'Adapter 代码', value: String(health.value?.pluginDir ?? `${root}/plugin`) },
    { label: '平台配置', value: `${root}/config` },
    { label: '运行数据', value: `${root}/data` },
  ]
})

async function refreshHealth() {
  healthLoading.value = true
  try {
    health.value = await backendHealth()
  } catch {
    health.value = null
  } finally {
    healthLoading.value = false
  }
}

async function copyText(value: string, label: string) {
  try {
    await navigator.clipboard.writeText(value)
    toast.success(`已复制${label}`)
  } catch {
    toast.error('复制失败', { description: value })
  }
}

/* ─────────────── Agent 同步 ─────────────── */

const agents = ref<AgentInfo[]>([])
const agentsLoading = ref(false)

async function loadAgents() {
  agentsLoading.value = true
  try {
    const res = await listAgents()
    agents.value = res.agents ?? []
  } catch {
    agents.value = []
  } finally {
    agentsLoading.value = false
  }
}

function defaultDir(agent: AgentInfo): string {
  const dirs = agent.skillDirs ?? []
  return (dirs.find((d) => d.default) ?? dirs[0])?.path ?? agent.path ?? '—'
}

/* ─────────────── 平台限制（后端 config/platform.json） ─────────────── */

const platformDraft = ref<{
  attachmentMaxMb: number
  previewMaxMb: number
  taskRetentionDays: number
  workspaceQuotaMb: number
} | null>(null)
const platformSaving = ref(false)

async function loadPlatformSettings() {
  try {
    const info = await systemInfo()
    if (info.platform) {
      platformDraft.value = {
        attachmentMaxMb: info.platform.attachmentMaxMb,
        previewMaxMb: info.platform.previewMaxMb,
        taskRetentionDays: info.platform.taskRetentionDays,
        workspaceQuotaMb: info.platform.workspaceQuotaMb,
      }
    }
  } catch {
    platformDraft.value = null
  }
}

async function savePlatformSettings() {
  if (!platformDraft.value) return
  platformSaving.value = true
  try {
    await savePlatformConfig({ ...platformDraft.value })
    toast.success('平台限制已保存', { description: '即时生效，无需重启 Controller' })
    await loadPlatformSettings()
  } catch (e) {
    toast.error('保存失败', { description: String((e as Error).message || e) })
  } finally {
    platformSaving.value = false
  }
}

/* ─────────────── 设备与授权 ─────────────── */

const device = ref<DeviceInfo | null>(null)
const deviceBusy = ref(false)
const rotateOpen = ref(false)

async function loadDevice() {
  try {
    device.value = await deviceInfo()
  } catch {
    device.value = null
  }
}

async function copyAgentToken() {
  try {
    const { token } = await deviceToken()
    await copyText(token, 'Agent 令牌')
  } catch (e) {
    toast.error('读取令牌失败', { description: String((e as Error).message || e) })
  }
}

async function rotateToken() {
  deviceBusy.value = true
  try {
    const result = await rotateDeviceToken()
    await loadDevice()
    rotateOpen.value = false
    await copyText(result.token, '新 Agent 令牌')
    toast.success('令牌已轮换', { description: '已配置的 Agent 需要重新同步' })
  } catch (e) {
    toast.error('轮换失败', { description: String((e as Error).message || e) })
  } finally {
    deviceBusy.value = false
  }
}

/* ─────────────── 保存 / 重置 ─────────────── */

const resetOpen = ref(false)

function setNumber(
  field: 'defaultTimeoutSeconds' | 'idleTimeoutSeconds' | 'maxConcurrency',
  value: string | number,
) {
  const n = Number(value)
  draft.value[field] = Number.isFinite(n) && n > 0 ? Math.round(n) : 0
}

function save() {
  const name = draft.value.platformName.trim()
  if (!name) {
    activeTab.value = 'basic'
    toast.error('请填写平台名称')
    return
  }
  if (draft.value.defaultTimeoutSeconds <= 0 || draft.value.idleTimeoutSeconds <= 0) {
    activeTab.value = 'defaults'
    toast.error('超时时间必须大于 0')
    return
  }
  if (draft.value.maxConcurrency <= 0) {
    activeTab.value = 'defaults'
    toast.error('最大并发必须大于 0')
    return
  }
  draft.value.platformName = name
  settings.update(clone(draft.value))
  draft.value = clone(settings.settings)
  applyTheme(draft.value.theme)
  toast.success('设置已保存', { description: '已写入本机存储，立即生效' })
}

function confirmReset() {
  settings.reset()
  draft.value = clone(settings.settings)
  applyTheme(draft.value.theme)
  resetOpen.value = false
  toast.success('已恢复默认设置')
}

onMounted(() => {
  void refreshHealth()
  void loadAgents()
  void loadDevice()
  void loadPlatformSettings()
})
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader
      title="系统设置"
      description="平台外观、Controller 连接、新建 Adapter 的默认参数与 Agent 同步信息。"
      :back="true"
    >
      <template #actions>
        <Button variant="outline" size="sm" @click="resetOpen = true">
          <RotateCcwIcon />
          恢复默认
        </Button>
        <Button size="sm" :disabled="!dirty" @click="save">
          <SaveIcon />
          保存设置
        </Button>
      </template>
    </PageHeader>

    <div class="grid gap-4 lg:grid-cols-[180px_minmax(0,1fr)]">
      <!-- 二级导航 -->
      <nav class="flex flex-col gap-1">
        <Button
          v-for="item in navItems"
          :key="item.key"
          variant="ghost"
          :class="cn('w-full justify-start gap-2', activeTab === item.key && 'bg-muted text-foreground')"
          @click="activeTab = item.key"
        >
          <component :is="item.icon" />
          {{ item.label }}
        </Button>
      </nav>

      <div class="flex min-w-0 flex-col gap-4">
        <!-- 常规 -->
        <FormSection
          v-if="activeTab === 'basic'"
          title="常规"
          description="这些设置保存在本机浏览器，保存后立即生效。"
        >
          <div class="grid gap-4">
            <div class="grid gap-2">
              <Label for="platform-name">平台名称</Label>
              <Input id="platform-name" v-model="draft.platformName" placeholder="SkillHub" />
              <p class="text-xs text-muted-foreground">显示在侧边栏与页面标题。</p>
            </div>

            <Separator />

            <div class="grid gap-2">
              <Label>主题</Label>
              <div class="grid gap-2 sm:grid-cols-3">
                <button
                  v-for="opt in themeOptions"
                  :key="opt.value"
                  type="button"
                  :class="[
                    'flex flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors',
                    draft.theme === opt.value
                      ? 'border-primary bg-primary/5 ring-1 ring-primary'
                      : 'border-border hover:bg-muted/50',
                  ]"
                  @click="pickTheme(opt.value)"
                >
                  <span class="flex items-center gap-1.5 text-sm font-medium">
                    <CheckIcon v-if="draft.theme === opt.value" class="size-3.5" />
                    {{ opt.label }}
                  </span>
                  <span class="text-xs text-muted-foreground">{{ opt.desc }}</span>
                </button>
              </div>
            </div>

            <Separator />

            <div class="grid gap-2 sm:max-w-xs">
              <Label for="time-format">时间格式</Label>
              <SelectField
                id="time-format"
                :model-value="draft.timeFormat"
                :options="timeFormatOptions"
                @update:model-value="draft.timeFormat = $event as AppSettings['timeFormat']"
              />
              <p class="text-xs text-muted-foreground">影响任务记录、日志等时间显示。</p>
            </div>

            <Separator />

            <div class="grid gap-2 sm:max-w-xs">
              <Label for="language">界面语言</Label>
              <Input id="language" model-value="简体中文" disabled />
              <p class="text-xs text-muted-foreground">当前仅提供简体中文界面。</p>
            </div>
          </div>
        </FormSection>

        <!-- 连接与目录 -->
        <FormSection
          v-if="activeTab === 'connection'"
          title="Controller 连接"
          description="前端通过同源 /api/backend 访问本机 Controller。"
        >
          <div class="grid gap-4">
            <div class="flex flex-wrap items-center gap-2">
              <Badge :variant="backendOnline ? 'default' : 'outline'">
                {{ backendOnline ? 'Controller 在线' : 'Controller 离线' }}
              </Badge>
              <span v-if="health" class="text-xs text-muted-foreground">
                v{{ health.version }} · PID {{ health.pid }} · 运行
                {{ Math.floor((health.uptime_s ?? 0) / 60) }} 分钟
              </span>
              <Button variant="outline" size="sm" :disabled="healthLoading" @click="refreshHealth">
                <RefreshCwIcon :class="healthLoading && 'animate-spin'" />
                重新检测
              </Button>
            </div>

            <div class="grid gap-2">
              <Label>服务地址</Label>
              <div class="flex items-center gap-2">
                <Input :model-value="origin" readonly class="font-mono text-xs" />
                <Button variant="outline" size="sm" @click="copyText(origin, '服务地址')">复制</Button>
              </div>
              <p class="text-xs text-muted-foreground">
                Controller 默认只监听 127.0.0.1，不对外网开放。
              </p>
            </div>

            <div class="grid gap-2">
              <Label>平台 API（给 Agent 用）</Label>
              <div class="flex items-center gap-2">
                <Input :model-value="apiBase" readonly class="font-mono text-xs" />
                <Button variant="outline" size="sm" @click="copyText(apiBase, '平台 API 地址')">
                  复制
                </Button>
              </div>
              <p class="text-xs text-muted-foreground">
                GET /skills 查看能力，POST /skills/&lt;id&gt;/invoke 调用。
                <button class="text-primary hover:underline" @click="router.push('/platform-api')">
                  查看接口文档
                </button>
              </p>
            </div>

            <Separator />

            <div class="grid gap-2">
              <Label>数据目录</Label>
              <div v-if="dirRows.length" class="divide-y divide-border rounded-lg border border-border">
                <div v-for="row in dirRows" :key="row.label" class="flex items-center gap-3 px-3 py-2">
                  <span class="w-28 shrink-0 text-xs text-muted-foreground">{{ row.label }}</span>
                  <span class="min-w-0 flex-1 truncate font-mono text-xs">{{ row.value }}</span>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">Controller 离线，无法读取目录。</p>
            </div>
          </div>
        </FormSection>

        <!-- 运行默认值 -->
        <FormSection
          v-if="activeTab === 'defaults'"
          title="运行默认值"
          description="仅作为新建 Adapter 的初始参数，已创建的 Adapter 不受影响。"
        >
          <div class="grid gap-4 sm:grid-cols-2">
            <div class="grid gap-1.5">
              <Label for="idle-timeout">空闲超时（秒）</Label>
              <Input
                id="idle-timeout"
                type="number"
                min="30"
                :model-value="draft.idleTimeoutSeconds"
                @update:model-value="setNumber('idleTimeoutSeconds', $event)"
              />
              <p class="text-xs text-muted-foreground">无请求多久后自动退出 adapter 进程。</p>
            </div>

            <div class="grid gap-1.5">
              <Label for="request-timeout">请求超时（秒）</Label>
              <Input
                id="request-timeout"
                type="number"
                min="1"
                :model-value="draft.defaultTimeoutSeconds"
                @update:model-value="setNumber('defaultTimeoutSeconds', $event)"
              />
              <p class="text-xs text-muted-foreground">单次 Skill 调用的最长等待时间。</p>
            </div>

            <div class="grid gap-1.5">
              <Label for="max-concurrency">最大并发</Label>
              <Input
                id="max-concurrency"
                type="number"
                min="1"
                :model-value="draft.maxConcurrency"
                @update:model-value="setNumber('maxConcurrency', $event)"
              />
              <p class="text-xs text-muted-foreground">同一 Adapter 同时处理的请求数。</p>
            </div>
          </div>

          <div class="mt-4 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
            实际值写入 `config/adapters/&lt;id&gt;.json` 的 `limits`，可在 Adapter 详情页查看。
          </div>

          <template v-if="platformDraft">
            <Separator class="my-5" />
            <p class="mb-3 text-sm font-medium">平台限制（后端）</p>
            <div class="grid gap-4 sm:grid-cols-2">
              <div class="grid gap-1.5">
                <Label for="attachment-max">附件大小上限（MB）</Label>
                <Input
                  id="attachment-max"
                  type="number"
                  min="1"
                  :model-value="platformDraft.attachmentMaxMb"
                  @update:model-value="
                    platformDraft && (platformDraft.attachmentMaxMb = Number($event) || 20)
                  "
                />
                <p class="text-xs text-muted-foreground">单次调用里每个附件的最大体积。</p>
              </div>
              <div class="grid gap-1.5">
                <Label for="preview-max">工作区预览上限（MB）</Label>
                <Input
                  id="preview-max"
                  type="number"
                  min="1"
                  :model-value="platformDraft.previewMaxMb"
                  @update:model-value="
                    platformDraft && (platformDraft.previewMaxMb = Number($event) || 20)
                  "
                />
                <p class="text-xs text-muted-foreground">
                  超过该大小的文件在预览页只显示下载，不渲染内容。
                </p>
              </div>
              <div class="grid gap-1.5">
                <Label for="workspace-quota">工作区配额默认值（MB）</Label>
                <Input
                  id="workspace-quota"
                  type="number"
                  min="0"
                  :model-value="platformDraft.workspaceQuotaMb"
                  @update:model-value="
                    platformDraft && (platformDraft.workspaceQuotaMb = Number($event) || 0)
                  "
                />
                <p class="text-xs text-muted-foreground">
                  只用于新建 Adapter；已有 Adapter 在详情页单独设置。
                </p>
              </div>
              <div class="grid gap-1.5">
                <Label for="task-retention">任务记录保留（天）</Label>
                <Input
                  id="task-retention"
                  type="number"
                  min="1"
                  :model-value="platformDraft.taskRetentionDays"
                  @update:model-value="
                    platformDraft && (platformDraft.taskRetentionDays = Number($event) || 7)
                  "
                />
                <p class="text-xs text-muted-foreground">超过天数的任务日志文件会被自动清理。</p>
              </div>
            </div>
            <Button
              class="mt-3"
              variant="outline"
              size="sm"
              :disabled="platformSaving"
              @click="savePlatformSettings"
            >
              <SaveIcon />
              {{ platformSaving ? '保存中…' : '保存平台限制' }}
            </Button>
            <p class="mt-2 text-xs text-muted-foreground">
              保存后立即生效，无需重启 Controller。工作区配额是新建 Adapter 时的默认值，
              已有 Adapter 在各自详情页单独设置；保留天数从下一次清理起生效。
            </p>
          </template>
        </FormSection>

        <!-- Agent 同步 -->
        <FormSection
          v-if="activeTab === 'agent'"
          title="Agent 同步"
          description="平台按内置目录写入 SKILL.md 与 index.json，同步动作在 Agent 页面执行。"
        >
          <div class="flex items-center justify-between gap-2">
            <p class="text-xs text-muted-foreground">
              共 {{ agents.length }} 个 Agent（{{ agents.filter((a) => a.kind === 'preset').length }} 个内置）
            </p>
            <Button variant="outline" size="sm" @click="router.push('/agents')">前往 Agent 页面</Button>
          </div>

          <div v-if="agents.length" class="mt-3 divide-y divide-border rounded-lg border border-border">
            <div v-for="agent in agents" :key="agent.id" class="flex items-center gap-3 px-3 py-2">
              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-1.5">
                  <span class="truncate text-sm">{{ agent.name }}</span>
                  <Badge variant="outline" class="text-[10px]">
                    {{ agent.kind === 'preset' ? '内置' : '自定义' }}
                  </Badge>
                </div>
                <p class="truncate font-mono text-[11px] text-muted-foreground">{{ defaultDir(agent) }}</p>
              </div>
            </div>
          </div>
          <p v-else-if="agentsLoading" class="mt-3 text-xs text-muted-foreground">读取中…</p>
          <p v-else class="mt-3 text-xs text-muted-foreground">Controller 离线，无法读取 Agent 列表。</p>
        </FormSection>

        <!-- 设备与授权 -->
        <FormSection
          v-if="activeTab === 'device'"
          title="设备与授权"
          description="令牌由本机密钥派生，与这台机器绑定；插件目录里不保存任何密钥。"
        >
          <div class="grid gap-5">
            <div class="flex flex-wrap items-center gap-2">
              <Badge :variant="device?.licensed ? 'default' : 'outline'">
                {{ device?.licensed ? '已授权' : '未授权' }}
              </Badge>
              <span class="text-xs text-muted-foreground">
                {{
                  device?.requireAgentToken
                    ? 'Agent API 已开启令牌校验（X-SkillHub-Token）'
                    : 'Agent API 未开启令牌校验（config/platform.json 可改）'
                }}
              </span>
            </div>

            <div class="grid gap-2">
              <Label>设备码</Label>
              <div class="flex items-center gap-2">
                <Input :model-value="device?.deviceId ?? '—'" readonly class="font-mono text-xs" />
                <Button
                  variant="outline"
                  size="sm"
                  :disabled="!device?.deviceId"
                  @click="copyText(device?.deviceId ?? '', '设备码')"
                >
                  复制
                </Button>
              </div>
              <p class="text-xs text-muted-foreground">
                由主机名、系统机器 ID 与网卡 MAC 计算；换机器会得到新的设备码。
              </p>
            </div>

            <div class="grid gap-2">
              <Label>Agent 令牌</Label>
              <div class="flex items-center gap-2">
                <Input :model-value="device?.tokenMasked ?? '—'" readonly class="font-mono text-xs" />
                <Button variant="outline" size="sm" @click="copyAgentToken">复制</Button>
                <Button variant="outline" size="sm" @click="rotateOpen = true">轮换</Button>
              </div>
              <p class="text-xs text-muted-foreground">
                同步 Skill 时会写入 Agent 人设；调用 <code class="font-mono">/api/agent/v1</code>
                时放在请求头 <code class="font-mono">X-SkillHub-Token</code>。
              </p>
            </div>

            <div class="rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
              令牌只在本机有效，用于隔离误调与跨站请求；本机进程仍可读取
              <code class="font-mono">data/secret.key</code>，它不是沙箱。
            </div>
          </div>
        </FormSection>

        <!-- 关于 -->
        <FormSection v-if="activeTab === 'about'" title="关于" description="版本信息与能力边界。">
          <div class="grid gap-4">
            <div class="grid gap-2 sm:grid-cols-2">
              <div class="rounded-lg border border-border px-3 py-2">
                <p class="text-xs text-muted-foreground">平台</p>
                <p class="text-sm font-medium">{{ settings.platformName }}</p>
              </div>
              <div class="rounded-lg border border-border px-3 py-2">
                <p class="text-xs text-muted-foreground">Controller</p>
                <p class="text-sm font-medium">{{ health?.version ?? '未连接' }}</p>
              </div>
            </div>

            <Separator />

            <div class="grid gap-2">
              <p class="text-sm font-medium">接入方式</p>
              <ul class="grid gap-1 text-xs text-muted-foreground">
                <li>· Embedded：在 Adapter 进程内用 @skill 实现</li>
                <li>· 本地 Web 直连：服务端嵌入 skillhub_web，平台直接调用</li>
                <li>· Web 代理：用 @skill(http=...) 转发到已有服务或第三方 API</li>
                <li>· Local Script：用 script.run 调本机命令行</li>
              </ul>
            </div>

            <Separator />

            <div class="grid gap-2">
              <p class="text-sm font-medium">技术栈</p>
              <p class="text-xs text-muted-foreground">
                Python 标准库 Controller · Vue 3 + Vite + Tailwind + shadcn-vue · JSON 配置（无数据库）
              </p>
            </div>
          </div>
        </FormSection>
      </div>
    </div>

    <ConfirmDialog
      v-model="rotateOpen"
      title="轮换 Agent 令牌？"
      description="旧令牌会立即失效，所有已配置的 Agent 需要重新同步人设。"
      confirm-label="轮换"
      :loading="deviceBusy"
      @confirm="rotateToken"
    />

    <ConfirmDialog
      v-model="resetOpen"
      title="恢复默认设置？"
      description="仅重置本机的界面偏好与运行默认值，不影响 Adapter、Skill 与 Agent 数据。"
      confirm-label="恢复默认"
      :destructive="false"
      @confirm="confirmReset"
    />
  </div>
</template>