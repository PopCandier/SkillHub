<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleCheckIcon, FileTextIcon, PlusIcon, RefreshCwIcon, Trash2Icon } from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/common/PageHeader.vue'
import FormSection from '@/components/common/FormSection.vue'
import SelectField from '@/components/common/SelectField.vue'
import { useCatalogStore } from '@/stores/catalog'
import {
  SKILL_CATEGORIES,
  type Skill,
  type SkillOutput,
  type SkillParameter,
  type SkillParamType,
} from '@/types'
import { buildSkillMd } from '@/lib/skillMd'
import { renderMarkdown } from '@/lib/markdown'
import { uid } from '@/lib/utils'
import { toast } from 'vue-sonner'

const route = useRoute()
const router = useRouter()
const catalog = useCatalogStore()

/* ───────────────────────── 表单模型 ───────────────────────── */

interface ParamDraft {
  id: string
  name: string
  type: string
  required: boolean
  defaultValue: string
  description: string
}

interface OutputDraft {
  id: string
  name: string
  type: string
  description: string
  example: string
}

const queryAdapterId = typeof route.query.adapterId === 'string' ? route.query.adapterId : ''
const initialAdapterId = queryAdapterId && catalog.adapterById(queryAdapterId) ? queryAdapterId : ''

const form = reactive({
  adapterId: initialAdapterId,
  name: '',
  key: '',
  description: '',
  category: SKILL_CATEGORIES[0],
  version: '1.0.0',
  enabled: true,
  mode: 'sync',
  timeoutSeconds: '300',
  maxConcurrency: '1',
  queueEnabled: true,
})

const paramDrafts = ref<ParamDraft[]>([])
const outputDrafts = ref<OutputDraft[]>([])
const errors = reactive<Record<string, string>>({})
const submitted = ref(false)
const saving = ref(false)

/* ───────────────────────── 选项 ───────────────────────── */

const adapterOptions = computed(() =>
  catalog.adapters.map((item) => ({ label: item.name, value: item.id })),
)

const categoryOptions = SKILL_CATEGORIES.map((item) => ({ label: item, value: item }))

const PARAM_TYPE_OPTIONS: { label: string; value: SkillParamType }[] = [
  { label: 'string（文本）', value: 'string' },
  { label: 'number（数字）', value: 'number' },
  { label: 'boolean（布尔）', value: 'boolean' },
  { label: 'object（对象）', value: 'object' },
  { label: 'array（数组）', value: 'array' },
  { label: 'file（文件路径）', value: 'file' },
  { label: 'image（图片路径）', value: 'image' },
]

const modeOptions = [
  { label: 'sync · 同步调用（直接返回结果）', value: 'sync' },
  { label: 'async · 异步任务（返回 task_id）', value: 'async' },
]

/* ───────────────────────── 校验 ───────────────────────── */

const KEY_PATTERN = /^[a-z][a-z0-9_]*$/

/** key 的实时校验：格式 + 与现有 Skill 查重 */
const keyIssue = computed(() => {
  const key = form.key.trim()
  if (!key) return ''
  if (!KEY_PATTERN.test(key)) return '只能使用小写字母、数字与下划线，且必须以字母开头'
  if (catalog.skills.some((item) => item.key === key)) return '该标识已被占用'
  return ''
})

function paramNameIssue(draft: ParamDraft): string {
  const name = draft.name.trim()
  if (!name) return '参数名称必填'
  if (/\s/.test(name)) return '参数名称不能包含空格'
  if (paramDrafts.value.some((item) => item.id !== draft.id && item.name.trim() === name)) return '参数名称重复'
  return ''
}

function outputNameIssue(draft: OutputDraft): string {
  const name = draft.name.trim()
  if (!name) return '输出名称必填'
  if (/\s/.test(name)) return '输出名称不能包含空格'
  if (outputDrafts.value.some((item) => item.id !== draft.id && item.name.trim() === name)) return '输出名称重复'
  return ''
}

/* ───────────────────────── 动态行 ───────────────────────── */

function addParamDraft() {
  paramDrafts.value.push({
    id: uid('param'),
    name: '',
    type: 'string',
    required: false,
    defaultValue: '',
    description: '',
  })
}

function removeParamDraft(id: string) {
  paramDrafts.value = paramDrafts.value.filter((item) => item.id !== id)
}

function addOutputDraft() {
  outputDrafts.value.push({
    id: uid('output'),
    name: '',
    type: 'string',
    description: '',
    example: '',
  })
}

function removeOutputDraft(id: string) {
  outputDrafts.value = outputDrafts.value.filter((item) => item.id !== id)
}

/* ───────────────────────── 提交数据 ───────────────────────── */

function buildParameters(): SkillParameter[] {
  return paramDrafts.value.map((draft) => ({
    id: draft.id,
    name: draft.name.trim(),
    type: draft.type as SkillParamType,
    required: draft.required,
    defaultValue: draft.defaultValue.trim() === '' ? null : draft.defaultValue,
    description: draft.description.trim(),
  }))
}

function buildOutputs(): SkillOutput[] {
  return outputDrafts.value.map((draft) => ({
    id: draft.id,
    name: draft.name.trim(),
    type: draft.type as SkillParamType,
    description: draft.description.trim(),
    example: draft.example.trim(),
  }))
}

function clearErrors() {
  for (const key of Object.keys(errors)) delete errors[key]
}

function validate(): boolean {
  clearErrors()

  if (!form.adapterId) errors.adapterId = '请选择所属 Adapter'
  if (!form.name.trim()) errors.name = '请填写 Skill 名称'

  const key = form.key.trim()
  if (!key) errors.key = '请填写唯一标识'
  else if (!KEY_PATTERN.test(key)) errors.key = '只能使用小写字母、数字与下划线，且必须以字母开头'
  else if (catalog.skills.some((item) => item.key === key)) errors.key = '该标识已被占用'

  if (!form.description.trim()) errors.description = '请填写 Skill 描述'
  if (!form.version.trim()) errors.version = '请填写版本号'

  const timeout = Number(form.timeoutSeconds)
  if (!Number.isFinite(timeout) || timeout <= 0) errors.timeoutSeconds = '超时时间必须是大于 0 的数字'

  const concurrency = Number(form.maxConcurrency)
  if (!Number.isFinite(concurrency) || concurrency < 1 || !Number.isInteger(concurrency))
    errors.maxConcurrency = '最大并发必须是不小于 1 的整数'

  if (paramDrafts.value.some((draft) => paramNameIssue(draft) || !draft.type))
    errors.parameters = '输入参数存在未填写的名称 / 类型，请修正后再创建'

  if (outputDrafts.value.some((draft) => outputNameIssue(draft) || !draft.type))
    errors.outputs = '输出定义存在未填写的名称 / 类型，请修正后再创建'

  return Object.keys(errors).length === 0
}

async function submit() {
  if (saving.value) return
  submitted.value = true
  if (!validate()) {
    toast.error('请检查表单填写', { description: '标红的字段需要修正后再提交' })
    return
  }

  saving.value = true
  await new Promise((resolve) => setTimeout(resolve, 400))

  const created = catalog.createSkill({
    key: form.key.trim(),
    name: form.name.trim(),
    description: form.description.trim(),
    type: 'single',
    adapterId: form.adapterId,
    category: form.category,
    version: form.version.trim(),
    enabled: form.enabled,
    parameters: buildParameters(),
    outputs: buildOutputs(),
    execution: {
      mode: form.mode === 'async' ? 'async' : 'sync',
      timeoutSeconds: Number(form.timeoutSeconds),
      maxConcurrency: Number(form.maxConcurrency),
      queueEnabled: form.queueEnabled,
    },
    examples: [],
  })

  saving.value = false
  toast.success('Skill 创建成功', { description: `${created.name}（${created.key}）` })
  router.push(`/skills/${created.id}`)
}

function cancel() {
  router.push('/skills')
}

/* ───────────────────────── 实时预览 ───────────────────────── */

const PREVIEW_GENERATED_AT = new Date()

const previewAdapter = computed(() => catalog.adapterById(form.adapterId))
const previewEnvironment = computed(() => {
  const adapter = previewAdapter.value
  return adapter ? catalog.environmentById(adapter.environmentId) : undefined
})

const previewSkill = computed<Skill>(() => ({
  id: 'skl_preview',
  key: form.key.trim() || 'skill_key',
  name: form.name.trim() || '未命名 Skill',
  description: form.description.trim() || '（尚未填写能力说明）',
  type: 'single',
  adapterId: form.adapterId,
  category: form.category,
  version: form.version.trim() || '1.0.0',
  enabled: form.enabled,
  parameters: buildParameters(),
  outputs: buildOutputs(),
  execution: {
    mode: form.mode === 'async' ? 'async' : 'sync',
    timeoutSeconds: Number(form.timeoutSeconds) || 0,
    maxConcurrency: Number(form.maxConcurrency) || 0,
    queueEnabled: form.queueEnabled,
  },
  examples: [],
  createdAt: PREVIEW_GENERATED_AT.toISOString(),
  updatedAt: PREVIEW_GENERATED_AT.toISOString(),
}))

const previewMarkdown = computed(() =>
  buildSkillMd({
    skill: previewSkill.value,
    adapter: previewAdapter.value,
    environment: previewEnvironment.value,
    generatedAt: PREVIEW_GENERATED_AT,
  }),
)

const previewHtml = computed(() => renderMarkdown(previewMarkdown.value))

const paramIssueCount = computed(
  () => paramDrafts.value.filter((draft) => paramNameIssue(draft) || !draft.type).length,
)

const outputIssueCount = computed(
  () => outputDrafts.value.filter((draft) => outputNameIssue(draft) || !draft.type).length,
)
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader
      title="创建 Skill"
      description="Skill 元数据是能力定义的唯一可信来源，SKILL.md 将由它自动生成。"
    >
      <template #actions>
        <Button variant="outline" size="sm" @click="cancel">取消</Button>
        <Button size="sm" :disabled="saving" @click="submit">
          <RefreshCwIcon v-if="saving" class="animate-spin" />
          {{ saving ? '创建中…' : '创建 Skill' }}
        </Button>
      </template>
    </PageHeader>

    <!-- 1. 基本信息 -->
    <FormSection title="基本信息" description="Skill 的身份信息；唯一标识创建后不可修改。">
      <div class="flex flex-col gap-3">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="flex flex-col gap-2">
            <Label for="skill-adapter">所属 Adapter</Label>
            <SelectField
              id="skill-adapter"
              v-model="form.adapterId"
              :options="adapterOptions"
              placeholder="请选择所属 Adapter"
            />
            <p v-if="errors.adapterId" class="text-xs text-destructive">{{ errors.adapterId }}</p>
            <p v-else class="text-xs text-muted-foreground">Skill 必须归属于一个已接入的 Adapter</p>
          </div>

          <div class="flex flex-col gap-2">
            <Label for="skill-name">Skill 名称</Label>
            <Input
              id="skill-name"
              v-model="form.name"
              :aria-invalid="!!errors.name"
              placeholder="例如：图片文字识别"
            />
            <p v-if="errors.name" class="text-xs text-destructive">{{ errors.name }}</p>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="flex flex-col gap-2">
            <Label for="skill-key">唯一标识 key</Label>
            <Input
              id="skill-key"
              v-model="form.key"
              class="font-mono"
              :aria-invalid="!!errors.key || !!keyIssue"
              placeholder="例如：image_ocr"
            />
            <p v-if="errors.key" class="text-xs text-destructive">{{ errors.key }}</p>
            <p v-else-if="keyIssue" class="text-xs text-destructive">{{ keyIssue }}</p>
            <p v-else class="text-xs text-muted-foreground">小写字母、数字、下划线，供 Agent 调用</p>
          </div>

          <div class="grid grid-cols-2 gap-3">
            <div class="flex flex-col gap-2">
              <Label for="skill-category">分类</Label>
              <SelectField id="skill-category" v-model="form.category" :options="categoryOptions" />
            </div>
            <div class="flex flex-col gap-2">
              <Label for="skill-version">版本</Label>
              <Input
                id="skill-version"
                v-model="form.version"
                :aria-invalid="!!errors.version"
                placeholder="1.0.0"
              />
              <p v-if="errors.version" class="text-xs text-destructive">{{ errors.version }}</p>
            </div>
          </div>
        </div>

        <div class="flex flex-col gap-2">
          <Label for="skill-description">描述</Label>
          <Textarea
            id="skill-description"
            v-model="form.description"
            rows="3"
            :aria-invalid="!!errors.description"
            placeholder="面向 Agent 的能力说明：这个 Skill 做什么、输入什么、返回什么"
          />
          <p v-if="errors.description" class="text-xs text-destructive">{{ errors.description }}</p>
          <p v-else class="text-xs text-muted-foreground">这段描述会作为 SKILL.md 的「能力说明」小节</p>
        </div>

        <label class="flex items-center gap-2 text-sm">
          <Checkbox v-model="form.enabled" />
          启用
          <span class="text-xs text-muted-foreground">（禁用后 Agent 调用会返回 SKILL_DISABLED）</span>
        </label>
      </div>
    </FormSection>

    <!-- 2. 执行配置 -->
    <FormSection title="执行配置" description="影响调用排队、超时与并发控制，会写入 SKILL.md 的归属表。">
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="flex flex-col gap-2">
          <Label for="skill-mode">执行模式</Label>
          <SelectField id="skill-mode" v-model="form.mode" :options="modeOptions" />
          <p class="text-xs text-muted-foreground">长耗时能力建议使用异步任务</p>
        </div>

        <div class="flex flex-col gap-2">
          <Label for="skill-timeout">超时（秒）</Label>
          <Input
            id="skill-timeout"
            v-model="form.timeoutSeconds"
            type="number"
            :aria-invalid="!!errors.timeoutSeconds"
          />
          <p v-if="errors.timeoutSeconds" class="text-xs text-destructive">{{ errors.timeoutSeconds }}</p>
        </div>

        <div class="flex flex-col gap-2">
          <Label for="skill-concurrency">最大并发</Label>
          <Input
            id="skill-concurrency"
            v-model="form.maxConcurrency"
            type="number"
            :aria-invalid="!!errors.maxConcurrency"
          />
          <p v-if="errors.maxConcurrency" class="text-xs text-destructive">{{ errors.maxConcurrency }}</p>
        </div>

        <div class="flex flex-col gap-2">
          <Label>任务排队</Label>
          <label class="flex h-8 items-center gap-2 text-sm">
            <Checkbox v-model="form.queueEnabled" />
            {{ form.queueEnabled ? '超出并发时排队' : '直接拒绝' }}
          </label>
        </div>
      </div>
    </FormSection>

    <!-- 3. 输入参数 -->
    <FormSection title="输入参数" description="参数表会写入 SKILL.md，并由 Adapter 端按 Schema 再次校验。">
      <template #actions>
        <Button size="sm" @click="addParamDraft">
          <PlusIcon />
          新增参数
        </Button>
      </template>

      <div class="flex flex-col gap-3">
        <p
          v-if="!paramDrafts.length"
          class="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-muted-foreground"
        >
          还没有输入参数，没有参数的 Skill 只能执行固定行为。
        </p>

        <div
          v-for="(draft, index) in paramDrafts"
          :key="draft.id"
          class="flex flex-col gap-3 rounded-lg border border-border p-3"
        >
          <div class="flex items-center justify-between">
            <span class="text-xs text-muted-foreground">参数 {{ index + 1 }}</span>
            <Button variant="ghost" size="icon-sm" aria-label="删除参数" @click="removeParamDraft(draft.id)">
              <Trash2Icon class="text-destructive" />
            </Button>
          </div>

          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div class="flex flex-col gap-1.5">
              <Label :for="`param-name-${draft.id}`">名称</Label>
              <Input
                :id="`param-name-${draft.id}`"
                v-model="draft.name"
                class="font-mono"
                :aria-invalid="!!paramNameIssue(draft)"
                placeholder="例如：image_path"
              />
              <p v-if="paramNameIssue(draft)" class="text-xs text-destructive">{{ paramNameIssue(draft) }}</p>
            </div>

            <div class="flex flex-col gap-1.5">
              <Label :for="`param-type-${draft.id}`">类型</Label>
              <SelectField
                :id="`param-type-${draft.id}`"
                v-model="draft.type"
                :options="PARAM_TYPE_OPTIONS"
                placeholder="请选择类型"
              />
            </div>

            <div class="flex flex-col gap-1.5">
              <Label :for="`param-default-${draft.id}`">默认值</Label>
              <Input :id="`param-default-${draft.id}`" v-model="draft.defaultValue" placeholder="留空表示无默认值" />
            </div>

            <div class="flex flex-col gap-1.5">
              <Label>必填</Label>
              <label class="flex h-8 items-center gap-2 text-sm">
                <Checkbox v-model="draft.required" />
                {{ draft.required ? '必填' : '可选' }}
              </label>
            </div>
          </div>

          <div class="flex flex-col gap-1.5">
            <Label :for="`param-desc-${draft.id}`">描述</Label>
            <Input :id="`param-desc-${draft.id}`" v-model="draft.description" placeholder="给 Agent 看的参数说明" />
          </div>
        </div>

        <p v-if="errors.parameters" class="text-xs text-destructive">{{ errors.parameters }}</p>
      </div>
    </FormSection>

    <!-- 4. 输出定义 -->
    <FormSection title="输出定义" description="声明返回字段与示例，示例值会用于调用测试的 Mock 数据。">
      <template #actions>
        <Button size="sm" @click="addOutputDraft">
          <PlusIcon />
          新增输出
        </Button>
      </template>

      <div class="flex flex-col gap-3">
        <p
          v-if="!outputDrafts.length"
          class="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-muted-foreground"
        >
          还没有输出定义，建议至少声明一个字段，便于 Agent 理解返回结构。
        </p>

        <div
          v-for="(draft, index) in outputDrafts"
          :key="draft.id"
          class="flex flex-col gap-3 rounded-lg border border-border p-3"
        >
          <div class="flex items-center justify-between">
            <span class="text-xs text-muted-foreground">输出 {{ index + 1 }}</span>
            <Button variant="ghost" size="icon-sm" aria-label="删除输出" @click="removeOutputDraft(draft.id)">
              <Trash2Icon class="text-destructive" />
            </Button>
          </div>

          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div class="flex flex-col gap-1.5">
              <Label :for="`output-name-${draft.id}`">名称</Label>
              <Input
                :id="`output-name-${draft.id}`"
                v-model="draft.name"
                class="font-mono"
                :aria-invalid="!!outputNameIssue(draft)"
                placeholder="例如：text"
              />
              <p v-if="outputNameIssue(draft)" class="text-xs text-destructive">{{ outputNameIssue(draft) }}</p>
            </div>

            <div class="flex flex-col gap-1.5">
              <Label :for="`output-type-${draft.id}`">类型</Label>
              <SelectField
                :id="`output-type-${draft.id}`"
                v-model="draft.type"
                :options="PARAM_TYPE_OPTIONS"
                placeholder="请选择类型"
              />
            </div>

            <div class="flex flex-col gap-1.5 sm:col-span-2">
              <Label :for="`output-desc-${draft.id}`">描述</Label>
              <Input :id="`output-desc-${draft.id}`" v-model="draft.description" placeholder="返回值的含义" />
            </div>
          </div>

          <div class="flex flex-col gap-1.5">
            <Label :for="`output-example-${draft.id}`">示例</Label>
            <Input :id="`output-example-${draft.id}`" v-model="draft.example" placeholder="例如：识别出的文字" />
          </div>
        </div>

        <p v-if="errors.outputs" class="text-xs text-destructive">{{ errors.outputs }}</p>
      </div>
    </FormSection>

    <!-- 5. 实时预览 -->
    <FormSection title="SKILL.md 实时预览" description="预览为实时生成，保存后才是正式产物。">
      <template #actions>
        <div class="flex items-center gap-2">
          <FileTextIcon class="text-primary" />
          <Badge variant="secondary">实时生成</Badge>
        </div>
      </template>

      <div class="max-h-[70vh] overflow-y-auto rounded-lg border border-border p-3">
        <div class="markdown-body" v-html="previewHtml" />
      </div>

      <p class="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground">
        <CircleCheckIcon class="text-status-running" />
        正式产物由元数据生成，创建后可在详情页复制、下载或重新生成。
      </p>
    </FormSection>

    <!-- 底部操作条 -->
    <div class="sticky bottom-4 z-10 flex flex-wrap items-center justify-end gap-2 rounded-lg border border-border bg-card px-4 py-3">
      <span class="mr-auto text-xs text-muted-foreground">
        共 {{ paramDrafts.length }} 个输入参数 · {{ outputDrafts.length }} 个输出定义
        <template v-if="submitted && (paramIssueCount || outputIssueCount)">
          · 待修正 {{ paramIssueCount + outputIssueCount }} 项
        </template>
      </span>
      <Button variant="outline" size="sm" :disabled="saving" @click="cancel">取消</Button>
      <Button size="sm" :disabled="saving" @click="submit">
        <RefreshCwIcon v-if="saving" class="animate-spin" />
        {{ saving ? '创建中…' : '创建 Skill' }}
      </Button>
    </div>
  </div>
</template>
