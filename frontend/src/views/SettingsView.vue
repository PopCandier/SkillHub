<script setup lang="ts">
import { computed, ref, type Component } from 'vue'
import {
  BotIcon,
  GaugeIcon,
  InfoIcon,
  KeyIcon,
  PlusIcon,
  RotateCcwIcon,
  SaveIcon,
  SettingsIcon,
  ShieldCheckIcon,
  Trash2Icon,
  TriangleAlertIcon,
  ArrowLeftIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Switch } from '@/components/ui/switch'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import PageHeader from '@/components/common/PageHeader.vue'
import FormSection from '@/components/common/FormSection.vue'
import SelectField from '@/components/common/SelectField.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { useSettingsStore } from '@/stores/settings'
import type { ApiKeyItem, AppSettings } from '@/types'
import { clone, cn, formatDateTime, uid } from '@/lib/utils'
import { toast } from 'vue-sonner'

const settings = useSettingsStore()

/** 本地草稿：点「保存设置」才写回 store */
const draft = ref<AppSettings>(clone(settings.settings))

type TabKey = 'basic' | 'agent' | 'runtime' | 'security' | 'about'

const activeTab = ref<TabKey>('basic')

const navItems: { key: TabKey; label: string; icon: Component }[] = [
  { key: 'basic', label: '基础设置', icon: SettingsIcon },
  { key: 'agent', label: 'Agent 配置', icon: BotIcon },
  { key: 'runtime', label: '运行设置', icon: GaugeIcon },
  { key: 'security', label: '安全设置', icon: ShieldCheckIcon },
  { key: 'about', label: '关于', icon: InfoIcon },
]

const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(settings.settings))

/* ─────────────── 基础设置 ─────────────── */

const errors = ref<{ platformName?: string }>({})

const languageOptions = [
  { label: '简体中文', value: 'zh-CN' },
  { label: 'English', value: 'en-US' },
]
const themeOptions = [
  { label: '浅色', value: 'light' },
  { label: '深色', value: 'dark' },
  { label: '跟随系统', value: 'system' },
]
const timeFormatOptions = [
  { label: '24 小时制', value: '24h' },
  { label: '12 小时制', value: '12h' },
]
const logLevelOptions = [
  { label: '调试 (debug)', value: 'debug' },
  { label: '信息 (info)', value: 'info' },
  { label: '警告 (warn)', value: 'warn' },
  { label: '错误 (error)', value: 'error' },
]

function setLanguage(value: string) {
  draft.value.language = value as AppSettings['language']
}
function setTheme(value: string) {
  draft.value.theme = value as AppSettings['theme']
}
function setTimeFormat(value: string) {
  draft.value.timeFormat = value as AppSettings['timeFormat']
}
function setLogLevel(value: string) {
  draft.value.logLevel = value as AppSettings['logLevel']
}
function setNumberField(field: 'defaultTimeoutSeconds' | 'maxConcurrency', value: string | number) {
  const n = Number(value)
  draft.value[field] = Number.isFinite(n) && n > 0 ? Math.round(n) : 0
}

/* ─────────────── Agent 配置 ─────────────── */

const scanDirInput = ref('')

function addScanDir() {
  const dir = scanDirInput.value.trim()
  if (!dir) {
    toast.error('请输入目录路径')
    return
  }
  if (draft.value.agentScanDirs.includes(dir)) {
    toast.error('该目录已在列表中', { description: dir })
    return
  }
  draft.value.agentScanDirs.push(dir)
  scanDirInput.value = ''
  toast.success('已添加扫描目录', { description: '保存设置后生效' })
}

function removeScanDir(dir: string) {
  draft.value.agentScanDirs = draft.value.agentScanDirs.filter((d) => d !== dir)
  toast.success('已移除扫描目录', { description: dir })
}

/* ─────────────── 安全设置 ─────────────── */

const tokenDialogOpen = ref(false)
const newTokenName = ref('')
const tokenError = ref('')

function openTokenDialog() {
  newTokenName.value = ''
  tokenError.value = ''
  tokenDialogOpen.value = true
}

/** 生成脱敏令牌值：只保留前缀与 4 位尾号 */
function generateMasked(): string {
  const tail = Math.random().toString(36).slice(2, 6).padEnd(4, '0')
  return `sk-local-${'•'.repeat(12)}${tail}`
}

function addToken() {
  const name = newTokenName.value.trim()
  if (!name) {
    tokenError.value = '请输入令牌名称'
    return
  }
  if (draft.value.apiKeys.some((k) => k.name === name)) {
    tokenError.value = '同名令牌已存在'
    return
  }
  draft.value.apiKeys.push({
    id: uid('key'),
    name,
    masked: generateMasked(),
    createdAt: new Date().toISOString(),
  })
  tokenDialogOpen.value = false
  toast.success('已生成访问令牌', { description: '保存设置后生效' })
}

function removeToken(key: ApiKeyItem) {
  draft.value.apiKeys = draft.value.apiKeys.filter((k) => k.id !== key.id)
  toast.success('已删除令牌', { description: key.name })
}

/* ─────────────── 关于 ─────────────── */

const boundaries = [
  '平台只负责登记、编排与代理调用，不接管 AI 项目的训练与模型权重管理。',
  'Environment / Runtime / Adapter / Skill 语义严格分离，Skill 元数据是唯一可信源。',
  'SKILL.md 只能由平台模板生成，页面不提供手工改写入口（仅可复制、下载、重新生成）。',
  '依赖检测通过本机 Node 服务真实执行 Python 解释器读取；CPU / 内存 / GPU 等系统指标当前仍为占位数据。',
]

/* ─────────────── 保存 / 恢复默认 ─────────────── */

const resetOpen = ref(false)

function save() {
  const name = draft.value.platformName.trim()
  if (!name) {
    errors.value = { platformName: '请输入平台名称' }
    activeTab.value = 'basic'
    toast.error('请先完善必填项')
    return
  }
  draft.value.platformName = name
  settings.update(clone(draft.value))
  draft.value = clone(settings.settings)
  errors.value = {}
  toast.success('设置已保存', { description: '配置已写入本机存储' })
}

function confirmReset() {
  settings.reset()
  draft.value = clone(settings.settings)
  errors.value = {}
  resetOpen.value = false
  toast.success('已恢复默认设置')
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="系统设置" description="配置平台基础信息、Agent 集成、运行参数与安全策略。">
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
        <!-- 1. 基础设置 -->
        <FormSection v-if="activeTab === 'basic'" title="基础设置" description="平台名称、默认语言与展示偏好。">
          <div class="grid gap-4 sm:grid-cols-2">
            <div class="grid gap-2 sm:col-span-2">
              <Label for="platform-name">平台名称</Label>
              <Input
                id="platform-name"
                :model-value="draft.platformName"
                class="h-9"
                placeholder="例如：SkillHub"
                :aria-invalid="!!errors.platformName"
                @update:model-value="draft.platformName = String($event)"
              />
              <p v-if="errors.platformName" class="text-xs text-destructive">{{ errors.platformName }}</p>
              <p v-else class="text-xs text-muted-foreground">显示在侧边栏、登录页与 SKILL.md 头部，必填。</p>
            </div>

            <div class="grid gap-2">
              <Label for="platform-language">默认语言</Label>
              <SelectField
                id="platform-language"
                :model-value="draft.language"
                :options="languageOptions"
                @update:model-value="setLanguage"
              />
            </div>

            <div class="grid gap-2">
              <Label for="platform-theme">默认主题</Label>
              <SelectField
                id="platform-theme"
                :model-value="draft.theme"
                :options="themeOptions"
                @update:model-value="setTheme"
              />
            </div>

            <div class="grid gap-2">
              <Label for="platform-time-format">时间格式</Label>
              <SelectField
                id="platform-time-format"
                :model-value="draft.timeFormat"
                :options="timeFormatOptions"
                @update:model-value="setTimeFormat"
              />
            </div>
          </div>
        </FormSection>

        <!-- 2. Agent 配置 -->
        <FormSection v-if="activeTab === 'agent'" title="Agent 配置" description="Skill 产物输出位置与 Agent 扫描目录。">
          <div class="flex flex-col gap-4">
            <div class="grid gap-2">
              <Label for="skill-output-dir">Skill 输出目录</Label>
              <Input
                id="skill-output-dir"
                :model-value="draft.skillOutputDir"
                class="h-9 font-mono text-xs"
                placeholder="例如：F:/AI/SkillHub/skills"
                @update:model-value="draft.skillOutputDir = String($event)"
              />
              <p class="text-xs text-muted-foreground">SKILL.md 与 Skill 元数据落盘目录，需对 Agent 可读。</p>
            </div>

            <Separator />

            <div class="flex items-center justify-between gap-3">
              <div class="min-w-0">
                <p class="font-medium">自动生成 SKILL.md</p>
                <p class="text-xs text-muted-foreground">Skill 保存时同步生成 SKILL.md 到输出目录。</p>
              </div>
              <Switch v-model="draft.autoGenerateSkillMd" />
            </div>

            <Separator />

            <div class="flex flex-col gap-2">
              <div class="min-w-0">
                <p class="font-medium">Agent 扫描目录</p>
                <p class="text-xs text-muted-foreground">平台按以下目录扫描并登记 Agent 可见的 Skill。</p>
              </div>

              <div v-if="draft.agentScanDirs.length" class="divide-y divide-border rounded-lg border border-border">
                <div
                  v-for="dir in draft.agentScanDirs"
                  :key="dir"
                  class="flex items-center gap-2 px-3 py-1.5"
                >
                  <span class="min-w-0 flex-1 truncate font-mono text-xs">{{ dir }}</span>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    class="text-muted-foreground hover:text-destructive"
                    aria-label="移除扫描目录"
                    @click="removeScanDir(dir)"
                  >
                    <Trash2Icon />
                  </Button>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">暂'扫描目录，添加一个目录以启用扫描。</p>

              <div class="flex items-center gap-2">
                <Input
                  :model-value="scanDirInput"
                  class="h-9 font-mono text-xs"
                  placeholder="输入目录路径后添加"
                  @update:model-value="scanDirInput = String($event)"
                  @keyup.enter="addScanDir"
                />
                <Button variant="outline" size="sm" @click="addScanDir">
                  <PlusIcon />
                  添加
                </Button>
              </div>
            </div>
          </div>
        </FormSection>

        <!-- 3. 运行设置 -->
        <FormSection v-if="activeTab === 'runtime'" title="运行设置" description="任务超时、日志级别与并发控制。">
          <div class="grid gap-4 sm:grid-cols-2">
            <div class="grid gap-2">
              <Label for="default-timeout">默认任务超时（秒）</Label>
              <Input
                id="default-timeout"
                type="number"
                min="1"
                :model-value="draft.defaultTimeoutSeconds"
                class="h-9 tabular-nums"
                @update:model-value="setNumberField('defaultTimeoutSeconds', $event)"
              />
              <p class="text-xs text-muted-foreground">Skill 未单独配置超时时的兜底值，建议 300 - 3600。</p>
            </div>

            <div class="grid gap-2">
              <Label for="log-level">默认日志级别</Label>
              <SelectField
                id="log-level"
                :model-value="draft.logLevel"
                :options="logLevelOptions"
                @update:model-value="setLogLevel"
              />
            </div>

            <div class="grid gap-2">
              <Label for="max-concurrency">最大并发任务数</Label>
              <Input
                id="max-concurrency"
                type="number"
                min="1"
                :model-value="draft.maxConcurrency"
                class="h-9 tabular-nums"
                @update:model-value="setNumberField('maxConcurrency', $event)"
              />
              <p class="text-xs text-muted-foreground">超出并发的任务进入队列等待，不直接失败。</p>
            </div>
          </div>
        </FormSection>

        <!-- 4. 安全设置 -->
        <FormSection v-if="activeTab === 'security'" title="安全设置" description="访问令牌、密钥脱敏与本机登录策略。">
          <div class="flex flex-col gap-4">
            <div class="flex flex-col gap-2">
              <div class="flex items-center justify-between gap-2">
                <div class="min-w-0">
                  <p class="font-medium">访问令牌</p>
                  <p class="text-xs text-muted-foreground">供本机 Agent 调用 SkillHub 接口使用，仅保存脱敏值。</p>
                </div>
                <Button variant="outline" size="sm" @click="openTokenDialog">
                  <PlusIcon />
                  新增令牌
                </Button>
              </div>

              <div v-if="draft.apiKeys.length" class="divide-y divide-border rounded-lg border border-border">
                <div v-for="key in draft.apiKeys" :key="key.id" class="flex items-center gap-3 px-3 py-2">
                  <KeyIcon class="size-3.5 shrink-0 text-muted-foreground" />
                  <div class="min-w-0 flex-1">
                    <p class="truncate font-medium">{{ key.name }}</p>
                    <p class="truncate font-mono text-xs text-muted-foreground">{{ key.masked }}</p>
                  </div>
                  <span class="shrink-0 text-[10px] text-muted-foreground">
                    {{ formatDateTime(key.createdAt) }}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    class="text-muted-foreground hover:text-destructive"
                    aria-label="删除令牌"
                    @click="removeToken(key)"
                  >
                    <Trash2Icon />
                  </Button>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">暂'访问令牌，点击「新增令牌」生成。</p>
            </div>

            <Separator />

            <div class="flex flex-col gap-2.5">
              <label class="flex items-center gap-2">
                <Checkbox v-model="draft.maskSecrets" />
                <span>密钥脱敏</span>
                <span class="text-xs text-muted-foreground">界面与日志中隐藏密钥、令牌的完整值</span>
              </label>

              <label class="flex items-center gap-2">
                <Checkbox v-model="draft.allowLocalLogin" />
                <span>允许本机账号登录</span>
                <span class="text-xs text-muted-foreground">关闭后仅接受访问令牌调用</span>
              </label>
            </div>

            <div class="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700">
              <TriangleAlertIcon class="mt-0.5 shrink-0" />
              <span>
                访问令牌与密钥只保存在本机浏览器存储中，不会上传到任何远端服务；请在共享设备上关闭「允许本机账号登录」并保持密钥脱敏开启。
              </span>
            </div>
          </div>
        </FormSection>

        <!-- 5. 关于 -->
        <FormSection v-if="activeTab === 'about'" title="关于" description="产品信息与能力边界说明。">
          <div class="grid gap-4 sm:grid-cols-2">
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">产品名称</p>
              <p class="mt-0.5">{{ draft.platformName || 'SkillHub' }}</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">版本号</p>
              <p class="mt-0.5 tabular-nums">v0.1.0</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">构建版本</p>
              <p class="mt-0.5 truncate font-mono text-xs">2026.11.30-dev.1</p>
            </div>
            <div class="min-w-0">
              <p class="text-xs text-muted-foreground">版权</p>
              <p class="mt-0.5">© 2026 SkillHub · 本地 AI Skill 接入平台</p>
            </div>
          </div>

          <Separator class="my-4" />

          <div class="flex flex-col gap-2">
            <p class="font-medium">能力边界说明</p>
            <ul class="flex list-disc flex-col gap-1.5 pl-4 text-sm text-muted-foreground">
              <li v-for="line in boundaries" :key="line">{{ line }}</li>
            </ul>
          </div>
        </FormSection>
      </div>
    </div>

    <ConfirmDialog
      v-model="resetOpen"
      title="恢复默认设置"
      description="所有基础设置、Agent 配置、运行参数与安全策略都会回到初始值，当前访问令牌将被清空。"
      confirm-label="恢复默认"
      @confirm="confirmReset"
    />

    <Dialog v-model:open="tokenDialogOpen">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>新增访问令牌</DialogTitle>
          <DialogDescription>输入名称后生成令牌，页面仅展示脱敏值。</DialogDescription>
        </DialogHeader>

        <div class="grid gap-2">
          <Label for="token-name">令牌名称</Label>
          <Input
            id="token-name"
            :model-value="newTokenName"
            class="h-9"
            placeholder="例如：本机 Agent 调用令牌"
            :aria-invalid="!!tokenError"
            @update:model-value="newTokenName = String($event)"
          />
          <p v-if="tokenError" class="text-xs text-destructive">{{ tokenError }}</p>
        </div>

        <DialogFooter>
          <Button class="mr-auto" variant="outline" size="sm" @click="tokenDialogOpen = false"><ArrowLeftIcon /></Button>
          <Button size="sm" @click="addToken">生成令牌</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
