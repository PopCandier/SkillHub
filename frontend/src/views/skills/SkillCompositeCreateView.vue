<script setup lang="ts">
/**
 * 新建组合 Skill（画布版）
 *
 * 状态由 Vue Flow 自己托管（useVueFlow + addNodes/addEdges），
 * 不用 v-model 受控数组 —— 受控模式会与内部图状态互相覆盖，导致连线一放手就消失。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  VueFlow,
  ConnectionMode,
  Handle,
  MarkerType,
  Panel,
  Position,
  useVueFlow,
  type Connection,
  type Node,
} from '@vue-flow/core'
import { Background, BackgroundVariant } from '@vue-flow/background'
import { Controls } from '@vue-flow/controls'
import {
  ArrowLeftIcon,
  CheckIcon,
  EyeIcon,
  PlusIcon,
  RocketIcon,
  SearchIcon,
  Trash2Icon,
  LockIcon,
  PencilIcon,
} from '@lucide/vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Checkbox } from '@/components/ui/checkbox'
import PageHeader from '@/components/common/PageHeader.vue'
import SelectField from '@/components/common/SelectField.vue'
import { useCatalogStore } from '@/stores/catalog'
import { validateComposite } from '@/lib/composite'
import { buildSkillMd } from '@/lib/skillMd'
import { renderMarkdown } from '@/lib/markdown'
import { writeConfig } from '@/lib/host-api'
import { cn, uid } from '@/lib/utils'
import {
  SKILL_CATEGORIES,
  type CompositeFlowPositions,
  type CompositeReturnField,
  type CompositeStep,
  type SkillParamType,
  type SkillParameter,
} from '@/types'
import { toast } from 'vue-sonner'

import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'
import '@vue-flow/controls/dist/style.css'

const router = useRouter()
const route = useRoute()
const catalog = useCatalogStore()

/** 带着 ?id= 进来就是编辑已有组合 Skill，回填画布后覆盖保存 */
const editingId = computed(() => String(route.query.id || ''))
const isEditing = computed(() => !!editingId.value)

const FLOW_ID = 'composite-canvas'
const INPUT_ID = 'node-input'
const RETURN_ID = 'node-return'

/* ───────────────────────── Vue Flow（托管状态） ───────────────────────── */

const { nodes: flowNodes, edges: flowEdges, addNodes, removeNodes, addEdges, removeEdges, onConnect, updateNode, fitView } = useVueFlow(FLOW_ID)

const initialNodes: Node[] = [
  { id: INPUT_ID, type: 'composite-input', position: { x: 40, y: 200 }, data: {} },
  { id: RETURN_ID, type: 'composite-return', position: { x: 820, y: 200 }, data: {} },
]

/** 连线由 onConnect 手动写入内部图，带连接点类型校验：
 *  1) 执行槽只能连执行槽（UE4 式流程），数据点只能连数据点
 *  2) 同一节点内部的连接点不允许相连（参数自连无意义）
 *  3) exec-* 连接点 = 执行流（琥珀虚线，决定步骤顺序）
 *     in:/out: 连接点 = 数据绑定（参数级）
 */
onConnect((connection: Connection) => {
  const sh = String(connection.sourceHandle ?? '')
  const th = String(connection.targetHandle ?? '')
  const isExec = sh.startsWith('exec')
  if (isExec !== th.startsWith('exec')) return // 执行槽 ↔ 数据点 混合连接，拒绝
  if (connection.source === connection.target) return // 同一卡片内部禁止相连

  // 数据连线类型不匹配 → 弹框警告，用户可选择仍然连接
  const mismatch = checkTypeMismatch(connection)
  if (mismatch) {
    typeWarning.value = mismatch
    pendingConnection.value = connection
    return
  }
  addConnect(connection)
})

/** 真正写入连线并同步派生 */
function addConnect(connection: Connection) {
  const sh = String(connection.sourceHandle ?? '')
  const isExec = sh.startsWith('exec')
  addEdges([
    {
      id: uid('edge'),
      source: connection.source,
      target: connection.target,
      sourceHandle: connection.sourceHandle,
      targetHandle: connection.targetHandle,
      markerEnd: MarkerType.ArrowClosed,
      style: isExec
        ? { strokeWidth: 2.5, stroke: '#f59e0b', strokeDasharray: '6 4' }
        : { strokeWidth: 2.5, stroke: '#94a3b8' },
      class: isExec ? 'exec-connect' : undefined,
    } as any,
  ])
  // 立即同步派生（执行连接后马上生成入参/返回字段，不依赖 watch 时序）
  syncDerivedFromEdges()
}

/** 弹框确认后仍然连接 */
function applyPending() {
  if (pendingConnection.value) {
    addConnect(pendingConnection.value)
    pendingConnection.value = null
  }
  typeWarning.value = null
}

/** 数据连线两端参数类型检查：返回不匹配说明，null 表示通过 */
function checkTypeMismatch(conn: Connection): { from: string; to: string } | null {
  const sh = String(conn.sourceHandle ?? '')
  const th = String(conn.targetHandle ?? '')
  if (sh.startsWith('exec') || th.startsWith('exec')) return null

  const fromName = sh.replace(/^(in|out):/, '')
  const toName = th.replace(/^(in|ret):/, '')
  const sourceNode = (flowNodes.value as any[]).find((n) => n.id === conn.source)
  const targetNode = (flowNodes.value as any[]).find((n) => n.id === conn.target)
  const fromType =
    sourceNode?.type === 'composite-input'
      ? inputParams.value.find((p) => p.name === fromName)?.type
      : skillOf(sourceNode?.data?.skillId)?.outputs.find((o) => o.name === fromName)?.type
  const toType =
    targetNode?.type === 'composite-return'
      ? returnFields.value.find((f) => f.name === toName)?.type
      : skillOf(targetNode?.data?.skillId)?.parameters.find((p) => p.name === toName)?.type

  if (fromType && toType && fromType !== toType) {
    return { from: `${fromName} (${fromType})`, to: `${toName} (${toType})` }
  }
  return null
}

const pendingConnection = ref<Connection | null>(null)
const typeWarning = ref<{ from: string; to: string } | null>(null)
const typeWarnOpen = computed({
  get: () => !!typeWarning.value,
  set: (open: boolean) => {
    if (!open) typeWarning.value = null
  },
})

const paramTypeOptions: { label: string; value: SkillParamType }[] = [
  { label: 'string', value: 'string' },
  { label: 'number', value: 'number' },
  { label: 'boolean', value: 'boolean' },
  { label: 'object', value: 'object' },
  { label: 'array', value: 'array' },
  { label: 'file', value: 'file' },
  { label: 'image', value: 'image' },
]

/* ───────────────────────── 基本信息 ───────────────────────── */

const form = ref({
  key: '',
  name: '',
  description: '',
  category: 'OCR',
  version: '1.0.0',
  enabled: true,
  compositeType: 'pipeline' as 'pipeline' | 'checkpoint',
})
const categoryOptions = SKILL_CATEGORIES.map((c) => ({ label: c, value: c }))

/* ───────────────────────── 参数与字段 ───────────────────────── */

const inputParams = ref<SkillParameter[]>([])
const returnFields = ref<CompositeReturnField[]>([])

/* 结束节点配置的回调：成功 / 失败两组，按顺序执行 */
interface CallbackRow {
  skillId: string
  name: string
}
const callbacks = ref<{ on_complete: CallbackRow[]; on_error: CallbackRow[] }>({
  on_complete: [],
  on_error: [],
})

/** 画布上已添加的步骤节点可选（回调只能挂在已加入画布的 Skill 上） */
const callbackSkillOptions = computed(() =>
  skillNodes.value.map((n) => {
    const skill = skillOf((n.data as any).skillId)
    return { label: skill?.name ?? String((n.data as any).skillId), value: String((n.data as any).skillId) }
  }),
)

/** 某个 skill 已实现的、属于该 kind 的回调 */
function callbackNameOptions(skillId: string, kind: 'on_complete' | 'on_error') {
  const implemented = skillOf(skillId)?.lifecycle ?? []
  return (implemented.includes(kind) ? [kind] : []).map((k) => ({ label: k, value: k }))
}

function addCallback(kind: 'on_complete' | 'on_error') {
  const first = callbackSkillOptions.value[0]?.value ?? ''
  if (!first) {
    toast.error('先往画布添加 Skill 节点')
    return
  }
  callbacks.value[kind].push({ skillId: first, name: kind })
}

const singleSkills = computed(() => catalog.skills.filter((s) => s.type !== 'composite'))
const skillOf = (skillId: string) => singleSkills.value.find((s) => s.id === skillId)

const skillNodes = computed(() => (flowNodes.value as any[]).filter((n) => n.type === 'composite-skill'))
const edgeCount = computed(() => flowEdges.value.length)

function addInputParam() {
  inputParams.value.push({
    id: uid('param'),
    name: `param_${inputParams.value.length + 1}`,
    type: 'string',
    required: false,
    defaultValue: null,
    description: '',
  })
}

function removeInputParam(name: string) {
  const target = inputParams.value.find((p) => p.name === name)
  if (!target || target.derived) return // 派生入参不可删除，只能断开连线
  inputParams.value = inputParams.value.filter((p) => p.name !== name)
  for (const e of [...(flowEdges.value as any[])]) {
    if (e.source === INPUT_ID && e.sourceHandle === `in:${name}`) removeEdges([e.id])
  }
}

function addReturnField() {
  returnFields.value.push({ name: `field_${returnFields.value.length + 1}`, type: 'string', description: '', from: '' })
}

function removeReturnField(name: string) {
  returnFields.value = returnFields.value.filter((f) => f.name !== name)
  for (const e of [...(flowEdges.value as any[])]) {
    if (e.target === RETURN_ID && e.targetHandle === `ret:${name}`) removeEdges([e.id])
  }
}

/* ────────────── 连线自动吸附（派生组合入参 / 派生返回字段） ──────────────
 * 组合入参 → 首个 Skill：skill 的全部参数自动派生为组合入参（可删）
 * 末尾 Skill → 返回节点：skill 的全部输出自动派生为返回字段（可删）
 */

function syncDerivedFromEdges() {
  const makeEdge = (source: string, sourceHandle: string, target: string, targetHandle: string) => ({
    id: uid('edge'),
    source,
    sourceHandle,
    target,
    targetHandle,
    markerEnd: MarkerType.ArrowClosed,
    style: { strokeWidth: 2.5, stroke: '#94a3b8' },
  })

  // 1) 组合入参派生：输入节点连到某 Skill（执行槽或数据点均可），
  //    该 Skill 的全部参数自动吸附为组合入参，并自动连到对应参数
  for (const e of flowEdges.value as any[]) {
    if (e.source !== INPUT_ID) continue
    const node = (flowNodes.value as any[]).find((x) => x.id === e.target)
    if (node?.type !== 'composite-skill') continue
    const skill = skillOf(node.data?.skillId)
    if (!skill) continue

    for (const param of skill.parameters) {
      if (!inputParams.value.some((p) => p.name === param.name)) {
        inputParams.value.push({ ...param, id: uid('param'), derived: true })
      }
      const exists = (flowEdges.value as any[]).some(
        (x) =>
          x.source === INPUT_ID &&
          x.sourceHandle === `in:${param.name}` &&
          x.target === node.id &&
          x.targetHandle === `in:${param.name}`,
      )
      if (!exists) addEdges([makeEdge(INPUT_ID, `in:${param.name}`, node.id, `in:${param.name}`)])
    }
  }
  // 断开连线后不再被引用的派生入参一并移除
  const referenced = new Set<string>()
  for (const e of flowEdges.value as any[]) {
    if (e.source === INPUT_ID) referenced.add(String(e.sourceHandle ?? '').replace(/^in:/, ''))
  }
  inputParams.value = inputParams.value.filter((p) => !p.derived || referenced.has(p.name))

  // 2) 返回字段派生：Skill 连到返回节点时，
  //    该 Skill 的全部输出自动吸附为返回字段，并自动连到对应字段（可自行删除）
  for (const e of flowEdges.value as any[]) {
    if (e.target !== RETURN_ID) continue
    const node = (flowNodes.value as any[]).find((x) => x.id === e.source)
    if (node?.type !== 'composite-skill') continue
    const skill = skillOf(node.data?.skillId)
    if (!skill) continue

    for (const out of skill.outputs) {
      if (!returnFields.value.some((f) => f.name === out.name)) {
        returnFields.value.push({
          name: out.name,
          type: out.type,
          description: out.description,
          from: '',
          derived: true,
        })
      }
      const exists = (flowEdges.value as any[]).some(
        (x) =>
          x.source === node.id &&
          x.sourceHandle === `out:${out.name}` &&
          x.target === RETURN_ID &&
          x.targetHandle === `ret:${out.name}`,
      )
      if (!exists) addEdges([makeEdge(node.id, `out:${out.name}`, RETURN_ID, `ret:${out.name}`)])
    }
  }
}

/** 连线变化（新增/删除节点、删除连线）后同步派生参数与返回字段。
 *  编辑回填期间要跳过：保存下来的参数可能已经手工删过，不能再被派生补回来。 */
watch(
  () => flowEdges.value,
  () => {
    if (!hydrating.value) syncDerivedFromEdges()
  },
)

/* ───────────────────────── 编辑回填（?id=） ───────────────────────── */

const hydrating = ref(false)

/** 组合 Skill 保存的步骤 → 画布节点 + 连线 */
async function hydrateFromSaved() {
  if (!editingId.value) return
  if (!catalog.skills.length) await catalog.loadAll()

  const skill = catalog.skillById(editingId.value)
  if (!skill || skill.type !== 'composite') {
    toast.error('找不到这个组合 Skill', { description: editingId.value })
    router.replace('/skills')
    return
  }

  hydrating.value = true
  form.value = {
    key: skill.key,
    name: skill.name,
    description: skill.description,
    category: skill.category,
    version: skill.version,
    enabled: skill.enabled,
    compositeType: skill.compositeType ?? 'pipeline',
  }
  inputParams.value = skill.parameters.map((p) => ({ ...p, id: uid('param') }))
  returnFields.value = (skill.returns ?? []).map((r) => ({ ...r }))
  callbacks.value = {
    on_complete: (skill.callbacks?.on_complete ?? []).map((c) => ({
      skillId: String(c.skillId),
      name: String(c.name),
    })),
    on_error: (skill.callbacks?.on_error ?? []).map((c) => ({
      skillId: String(c.skillId),
      name: String(c.name),
    })),
  }

  const savedSteps = [...(skill.steps ?? [])].sort(
    (a, b) => Number(a.id.replace(/^s/, '')) - Number(b.id.replace(/^s/, '')),
  )
  // 旧数据只存了步骤坐标数组；新数据是 {input, return, steps}
  const savedPositions = skill.flowPositions
  const legacy = Array.isArray(savedPositions)
  const stepPositions = legacy ? savedPositions : (savedPositions?.steps ?? [])
  const inputPosition = legacy ? undefined : savedPositions?.input
  const returnPosition = legacy ? undefined : savedPositions?.return

  if (inputPosition) updateNode(INPUT_ID, { position: { ...inputPosition } })
  if (returnPosition) updateNode(RETURN_ID, { position: { ...returnPosition } })

  const nodes: Node[] = savedSteps.map((step, i) => ({
    id: `node-${uid('s')}`,
    type: 'composite-skill',
    position: stepPositions[i] ?? { x: 330 + (i % 2) * 290, y: 60 + Math.floor(i / 2) * 210 },
    data: { skillId: step.skillId, note: step.note ?? '', literals: {} },
  }))
  addNodes(nodes)

  const execStyle = { strokeWidth: 2.5, stroke: '#f59e0b', strokeDasharray: '6 4' }
  const dataStyle = { strokeWidth: 2.5, stroke: '#94a3b8' }
  const edges: any[] = []

  const execEdge = (source: string, target: string) => ({
    id: uid('edge'),
    source,
    target,
    sourceHandle: 'exec-out',
    targetHandle: 'exec-in',
    markerEnd: MarkerType.ArrowClosed,
    style: execStyle,
    class: 'exec-connect',
  })
  const dataEdge = (source: string, sourceHandle: string, target: string, targetHandle: string) => ({
    id: uid('edge'),
    source,
    sourceHandle,
    target,
    targetHandle,
    markerEnd: MarkerType.ArrowClosed,
    style: dataStyle,
  })

  // 执行链：输入 → s0 → s1 … → 返回
  if (nodes.length) {
    edges.push(execEdge(INPUT_ID, nodes[0].id))
    for (let i = 0; i < nodes.length - 1; i++) edges.push(execEdge(nodes[i].id, nodes[i + 1].id))
    edges.push(execEdge(nodes[nodes.length - 1].id, RETURN_ID))
  }

  // 数据绑定：$input.x / $steps.sN.data.y 还原成连线，其余当字面量
  savedSteps.forEach((step, i) => {
    const node = nodes[i]
    for (const [param, raw] of Object.entries(step.bindings ?? {})) {
      const value = String(raw ?? '')
      const fromInput = /^\$input\.(\w+)$/.exec(value)
      const fromStep = /^\$steps\.s(\d+)\.data\.(\w+)$/.exec(value)
      if (fromInput) {
        edges.push(dataEdge(INPUT_ID, `in:${fromInput[1]}`, node.id, `in:${param}`))
      } else if (fromStep) {
        const source = nodes[Number(fromStep[1])]
        if (source) edges.push(dataEdge(source.id, `out:${fromStep[2]}`, node.id, `in:${param}`))
      } else if (value) {
        ;(node.data as any).literals[param] = value
      }
    }
  })

  // 返回字段连线
  for (const field of returnFields.value) {
    const value = String(field.from ?? '')
    const fromInput = /^\$input\.(\w+)$/.exec(value)
    const fromStep = /^\$steps\.s(\d+)\.data\.(\w+)$/.exec(value)
    if (fromInput) edges.push(dataEdge(INPUT_ID, `in:${fromInput[1]}`, RETURN_ID, `ret:${field.name}`))
    else if (fromStep) {
      const source = nodes[Number(fromStep[1])]
      if (source) edges.push(dataEdge(source.id, `out:${fromStep[2]}`, RETURN_ID, `ret:${field.name}`))
    }
  }

  if (edges.length) addEdges(edges)
  await nextTick()
  hydrating.value = false
  // 初始 fitView 用的是默认布局，回填后重新对齐一次
  setTimeout(() => fitView({ padding: 0.2 }), 60)
}

const pickerOpen = ref(false)
const pickerKeyword = ref('')

const pickerList = computed(() => {
  const kw = pickerKeyword.value.trim().toLowerCase()
  return singleSkills.value.filter((s) => !kw || `${s.name} ${s.key}`.toLowerCase().includes(kw))
})

function addSkillNode(skillId: string) {
  const skill = skillOf(skillId)
  if (!skill) return
  const count = skillNodes.value.length
  addNodes([
    {
      id: `node-${uid('s')}`,
      type: 'composite-skill',
      position: { x: 330 + (count % 2) * 290, y: 60 + Math.floor(count / 2) * 210 },
      data: { skillId, note: '', literals: {} },
    },
  ])
  pickerOpen.value = false
  pickerKeyword.value = ''
  toast.success('已添加节点', { description: skill.name })
}

function removeSkillNode(id: string) {
  removeNodes([id], true)
  if (selectedId.value === id) inspectorOpen.value = false
}

/* ───────────────────────── 节点点击 → 检查器 ───────────────────────── */

const inspectorOpen = ref(false)
const selectedId = ref('')
const selectedNode = computed(() => (flowNodes.value as any[]).find((n) => n.id === selectedId.value))

function onNodeClick(payload: { node: Node }) {
  selectedId.value = payload.node.id
  inspectorOpen.value = true
}

/** 双击画布空白：Vue Flow 的双击缩放已关闭，这里只负责打开选择器 */
function onCanvasDblClick(e: MouseEvent) {
  const target = e.target as HTMLElement
  if (!target.closest('.vue-flow__pane')) return
  e.preventDefault()
  pickerOpen.value = true
}

/* ───────────────────────── 右键菜单（替代浏览器原生菜单） ───────────────────────── */

const ctxMenu = ref<{ x: number; y: number; target: 'edge' | 'node' | 'canvas' } | null>(null)
const ctxEdgeId = ref('')
const ctxNodeId = ref('')

function onCanvasContextMenu(e: MouseEvent) {
  e.preventDefault() // 阻止浏览器原生菜单
  const edgeEl = (e.target as HTMLElement).closest('.vue-flow__edge') as HTMLElement | null
  const nodeEl = (e.target as HTMLElement).closest('.vue-flow__node') as HTMLElement | null
  ctxEdgeId.value = ''
  ctxNodeId.value = ''
  if (edgeEl) {
    ctxEdgeId.value = edgeEl.getAttribute('data-id') ?? ''
    ctxMenu.value = { x: e.clientX, y: e.clientY, target: 'edge' }
  } else if (nodeEl && nodeEl.getAttribute('data-id') !== INPUT_ID && nodeEl.getAttribute('data-id') !== RETURN_ID) {
    ctxNodeId.value = nodeEl.getAttribute('data-id') ?? ''
    ctxMenu.value = { x: e.clientX, y: e.clientY, target: 'node' }
  } else {
    ctxMenu.value = { x: e.clientX, y: e.clientY, target: 'canvas' }
  }
}

function closeCtxMenu() {
  ctxMenu.value = null
}

function deleteCtxEdge() {
  if (ctxEdgeId.value) removeEdges([ctxEdgeId.value])
  closeCtxMenu()
}

function deleteCtxNode() {
  removeNodes([ctxNodeId.value], true)
  if (selectedId.value === ctxNodeId.value) inspectorOpen.value = false
  closeCtxMenu()
}

function openCtxInspector() {
  selectedId.value = ctxNodeId.value
  inspectorOpen.value = true
  closeCtxMenu()
}

function openCtxPicker() {
  pickerOpen.value = true
  closeCtxMenu()
}

function onDocClick(e: MouseEvent) {
  if (ctxMenu.value && !(e.target as HTMLElement).closest('.ctx-menu')) closeCtxMenu()
}

onMounted(() => document.addEventListener('click', onDocClick))
onBeforeUnmount(() => document.removeEventListener('click', onDocClick))
onMounted(() => void hydrateFromSaved())

/* ───────────────────────── 编译：画布 → steps / returns ───────────────────────── */

const compileResult = computed(() => {
  const skillNodeList = skillNodes.value
  const idOf = new Map(skillNodeList.map((n) => [n.id, n]))

  const upstream = new Map<string, Set<string>>()
  for (const n of skillNodeList) upstream.set(n.id, new Set())
  // 步骤顺序只由「执行槽」连线决定（UE4 蓝图式）；参数级数据连线不决定顺序
  for (const e of flowEdges.value as any[]) {
    if (!String(e.sourceHandle ?? '').startsWith('exec')) continue
    if (idOf.has(e.source) && idOf.has(e.target)) upstream.get(e.target)!.add(e.source)
  }

  const order: string[] = []
  const visited = new Set<string>()
  const visiting = new Set<string>()
  let hasCycle = false
  const visit = (id: string) => {
    if (visited.has(id)) return
    if (visiting.has(id)) {
      hasCycle = true
      return
    }
    visiting.add(id)
    for (const up of upstream.get(id) ?? []) visit(up)
    visiting.delete(id)
    visited.add(id)
    order.push(id)
  }
  skillNodeList.forEach((n) => visit(n.id))
  for (const n of skillNodeList) if (!visited.has(n.id)) order.push(n.id)

  const indexOf = new Map(order.map((id, i) => [id, i]))

  const bindingFrom = (sourceId: string, sourceHandle: string | null | undefined): string => {
    if (!sourceHandle) return ''
    const field = sourceHandle.replace(/^(in|out):/, '')
    if (sourceId === INPUT_ID) return `$input.${field}`
    if (idOf.has(sourceId)) {
      const idx = indexOf.get(sourceId)
      return idx === undefined ? '' : `$steps.s${idx}.data.${field}`
    }
    return ''
  }

  const steps: CompositeStep[] = order.map((nodeId, idx) => {
    const node = idOf.get(nodeId)!
    const data = node.data as { skillId: string; note: string; literals: Record<string, string> }
    const bindings: Record<string, string> = {}
    for (const param of skillOf(data.skillId)?.parameters ?? []) {
      const edge = (flowEdges.value as any[]).find(
        (e) => e.target === nodeId && e.targetHandle === `in:${param.name}`,
      )
      if (edge) bindings[param.name] = bindingFrom(edge.source, edge.sourceHandle)
      else if (data.literals?.[param.name]) bindings[param.name] = data.literals[param.name]
    }
    return { id: `s${idx}`, skillId: data.skillId, note: data.note ?? '', bindings }
  })

  const returns: CompositeReturnField[] = returnFields.value.map((f) => {
    const edge = (flowEdges.value as any[]).find(
      (e) => e.target === RETURN_ID && e.targetHandle === `ret:${f.name}`,
    )
    return { ...f, from: edge ? bindingFrom(edge.source, edge.sourceHandle) : '' }
  })

  return { steps, returns, hasCycle }
})

/* ───────────────────────── 校验 ───────────────────────── */

const errors = computed(() => {
  const list: string[] = []
  if (!form.value.name.trim()) list.push('请填写名称')
  if (!/^[a-z][a-z0-9_]*$/.test(form.value.key.trim())) list.push('唯一标识需为小写字母开头')
  if (catalog.skills.some((s) => s.key === form.value.key.trim() && s.id !== editingId.value)) {
    list.push('该标识已被占用')
  }
  const missing = compileResult.value.steps.filter((s) => !skillOf(s.skillId))
  if (missing.length) list.push(`步骤引用的 Skill 已不存在：${missing.map((s) => s.skillId).join('、')}`)
  if (compileResult.value.hasCycle) list.push('连线成环：请避免 Skill 之间循环依赖')
  list.push(
    ...validateComposite(
      {
        key: form.value.key.trim(),
        name: form.value.name.trim(),
        parameters: inputParams.value,
        steps: compileResult.value.steps,
        returns: compileResult.value.returns,
      },
      catalog.skills,
    ),
  )
  return [...new Set(list)]
})

/* ───────────────────────── 预览与保存 ───────────────────────── */

const previewOpen = ref(false)
const previewMd = computed(() => {
  const skill = {
    id: 'skl_preview',
    key: form.value.key.trim() || 'composite_key',
    name: form.value.name.trim() || '未命名组合 Skill',
    description: form.value.description.trim() || '（尚未填写能力说明）',
    type: 'composite' as const,
    adapterId: '',
    category: form.value.category,
    version: form.value.version.trim() || '1.0.0',
    enabled: form.value.enabled,
    parameters: inputParams.value,
    outputs: compileResult.value.returns.map((r) => ({
      id: r.name,
      name: r.name,
      type: r.type,
      description: r.description,
      example: '',
    })),
    execution: { mode: 'sync' as const, timeoutSeconds: 600, maxConcurrency: 1, queueEnabled: true },
    examples: [],
    steps: compileResult.value.steps,
    returns: compileResult.value.returns,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  }
  return renderMarkdown(buildSkillMd({ skill, allSkills: catalog.skills }))
})

const submitting = ref(false)

async function save() {
  if (errors.value.length) {
    toast.error('配置不完整', { description: errors.value[0] })
    return
  }
  submitting.value = true
  const { steps, returns } = compileResult.value

  // 画布节点坐标一并存下来（含开始/结束节点），下次编辑还原，不丢布局
  const positionOf = (id: string) => {
    const node = (flowNodes.value as any[]).find((n) => n.id === id)
    if (!node) return undefined
    return { x: Math.round(node.position?.x ?? 0), y: Math.round(node.position?.y ?? 0) }
  }
  const flowPositions: CompositeFlowPositions = {
    input: positionOf(INPUT_ID),
    return: positionOf(RETURN_ID),
    steps: skillNodes.value.map((n) => ({
      x: Math.round(n.position?.x ?? 0),
      y: Math.round(n.position?.y ?? 0),
    })),
  }

  const payload = {
    name: form.value.name.trim(),
    description: form.value.description.trim(),
    category: form.value.category,
    version: form.value.version.trim() || '1.0.0',
    enabled: form.value.enabled,
    compositeType: form.value.compositeType,
    parameters: inputParams.value,
    outputs: returns.map((r) => ({
      id: r.name,
      name: r.name,
      type: r.type,
      description: r.description,
      example: '',
    })),
    execution: { mode: 'sync' as const, timeoutSeconds: 600, maxConcurrency: 1, queueEnabled: true },
    steps,
    returns,
    flowPositions,
    callbacks: {
      on_complete: callbacks.value.on_complete.map((c) => ({ skillId: c.skillId, name: c.name })),
      on_error: callbacks.value.on_error.map((c) => ({ skillId: c.skillId, name: c.name })),
    },
  }

  if (isEditing.value) {
    await catalog.updateSkill(editingId.value, payload)
    submitting.value = false
    toast.success('组合 Skill 已更新', {
      description: `已写入 config/skills/${editingId.value}.json（${steps.length} 步）`,
    })
    router.push(`/skills/${editingId.value}`)
    return
  }

  const created = catalog.createSkill({
    key: form.value.key.trim(),
    ...payload,
    type: 'composite',
    adapterId: '',
    examples: [],
  })

  const persisted = await writeConfig('skills', created.id, created)
  submitting.value = false
  toast.success('组合 Skill 创建成功', {
    description: persisted
      ? `已写入 config/skills/${created.id}.json（${steps.length} 步）`
      : '已创建（Host API 未连接，仅保存在会话中）',
  })
  router.push(`/skills/${created.id}`)
}
</script>

<template>
  <div class="flex flex-col gap-3">
    <PageHeader
      back
      :title="isEditing ? '编辑组合 Skill' : '新建组合 Skill'"
      description="双击画布添加 Skill，拖动圆点把参数串起来，对外仍是一个普通 Skill。"
    >
      <template #actions>
        <Button variant="outline" size="sm" @click="previewOpen = true">
          <EyeIcon />
          预览 SKILL.md
        </Button>
        <Button size="sm" :disabled="submitting" @click="save">
          <RocketIcon />
          {{ isEditing ? '保存' : '创建' }}
        </Button>
      </template>
    </PageHeader>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div class="grid gap-1.5">
        <Label for="c-name">名称 <span class="text-destructive">*</span></Label>
        <Input id="c-name" v-model="form.name" class="h-8" placeholder="从图片生成海报" />
      </div>
      <div class="grid gap-1.5">
        <Label for="c-key">唯一标识 <span class="text-destructive">*</span></Label>
        <Input
          id="c-key"
          v-model="form.key"
          class="h-8 font-mono text-xs"
          placeholder="poster_from_image"
          :disabled="isEditing"
          :title="isEditing ? '唯一标识是 Agent 的调用入口，编辑时不允许修改' : undefined"
        />
      </div>
      <div class="grid gap-1.5">
        <Label>分类</Label>
        <SelectField v-model="form.category" :options="categoryOptions" />
      </div>
      <div class="grid gap-1.5">
        <Label for="c-desc">能力说明</Label>
        <Input id="c-desc" v-model="form.description" class="h-8" placeholder="先识别文案，再排版" />
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <label class="flex items-center gap-2 text-sm">
        <Checkbox v-model="form.enabled" />
        启用（Agent 可见）
      </label>
      <div class="flex items-center gap-1.5">
        <span class="text-xs text-muted-foreground">编排类型：</span>
        <button
          type="button"
          :class="cn(
            'rounded-md border px-2.5 py-1 text-xs',
            form.compositeType === 'pipeline'
              ? 'border-primary bg-primary/10 text-primary'
              : 'border-border text-muted-foreground hover:bg-accent',
          )"
          @click="form.compositeType = 'pipeline'"
        >
          固定流程
        </button>
        <button
          type="button"
          :class="cn(
            'rounded-md border px-2.5 py-1 text-xs',
            form.compositeType === 'checkpoint'
              ? 'border-primary bg-primary/10 text-primary'
              : 'border-border text-muted-foreground hover:bg-accent',
          )"
          @click="form.compositeType = 'checkpoint'"
        >
          Agent 介入
        </button>
      </div>
      <span class="text-xs text-muted-foreground">
        {{ form.compositeType === 'pipeline' ? '步骤顺序自动执行' : '步骤间 Agent 可改参数/加参数（开发中）' }}
      </span>
      <Button variant="outline" size="sm" @click="pickerOpen = true">
        <PlusIcon />
        添加 Skill 节点
      </Button>
      <span class="text-xs text-muted-foreground">已连线 {{ edgeCount }} 条</span>
    </div>

    <div
      class="relative h-[calc(100vh-320px)] min-h-[520px] w-full overflow-hidden rounded-xl border border-border bg-zinc-100"
      @dblclick="onCanvasDblClick"
      @contextmenu="onCanvasContextMenu"
    >
      <VueFlow
        :id="FLOW_ID"
        :nodes="initialNodes"
        :default-viewport="{ zoom: 1 }"
        :min-zoom="0.3"
        :max-zoom="1.6"
        :zoom-on-double-click="false"
        :default-edge-options="{
          style: { strokeWidth: 2.5, stroke: '#94a3b8' },
          markerEnd: MarkerType.ArrowClosed,
        }"
        :connection-mode="ConnectionMode.Loose"
        fit-view-on-init
        @node-click="onNodeClick"
      >
        <Background :variant="BackgroundVariant.Lines" :gap="20" pattern-color="#d4d4d8" />
        <Controls position="bottom-left" />

        <Panel position="top-left" class="!m-3 max-w-[290px] rounded-lg border border-border bg-white/95 px-3 py-2 text-xs shadow-sm">
          <p class="font-medium text-foreground">使用方式</p>
          <ol class="mt-1 flex list-decimal flex-col gap-0.5 pl-4 text-muted-foreground">
            <li>双击画布空白处 → 添加 Skill 节点</li>
            <li>拖动节点顶部<b class="text-amber-600">「执行」</b>槽连接流程（琥珀虚线，决定步骤顺序）</li>
            <li>数据绑定：从参数圆点拖到目标参数（连线后自动吸附派生入参/返回字段）</li>
            <li>点击节点 → 右侧编辑参数与字面量</li>
            <li>回到「输入」节点连到第一个 Skill，最后连到「返回」节点，完成后点右上角「创建」</li>
          </ol>
          <p v-if="skillNodes.length" class="mt-1 text-muted-foreground">节点 {{ skillNodes.length }} · 连线 {{ edgeCount }} 条</p>
          <p v-else class="mt-1 text-primary">还没有 Skill 节点，双击画布开始</p>
        </Panel>

        <!-- 输入节点 -->
        <template #node-composite-input>
          <div class="min-w-[190px] rounded-xl border-2 border-sky-300 bg-sky-50 py-2 shadow-sm">
            <!-- 执行槽出口 -->
            <div class="relative mb-2 flex items-center justify-end gap-2 border-b border-sky-200/60 px-3 pb-2 pt-1">
              <span class="text-[11px] font-medium text-amber-600">执行</span>
              <Handle id="exec-out" type="source" :position="Position.Right" class="!size-3.5 !border-2 !border-white exec-handle" />
            </div>
            <div class="mb-1 flex items-center gap-2 px-3">
              <Badge class="bg-sky-500 text-[10px] text-white">输入</Badge>
              <span class="text-[13px] font-medium">组合入参</span>
            </div>
            <div v-for="p in inputParams" :key="p.id" class="relative flex items-center justify-end gap-2 py-1 pl-3 pr-6">
              <span class="font-mono text-[13px]">{{ p.name }}</span>
              <Handle :id="`in:${p.name}`" type="source" :position="Position.Right" class="!size-3 !border-2 !border-white !bg-sky-500" />
            </div>
            <p v-if="!inputParams.length" class="px-3 text-[11px] text-muted-foreground">点击节点添加参数</p>
          </div>
        </template>

        <!-- Skill 节点 -->
        <template #node-composite-skill="nodeProps">
          <div class="min-w-[220px] rounded-xl border border-border bg-card py-2 shadow-sm">
            <!-- 执行槽（UE4 蓝图式：入口在左、出口在右） -->
            <div class="relative mb-1 flex items-center justify-between gap-2 border-b border-border px-3 pb-1.5 pt-1.5">
              <Handle id="exec-in" type="target" :position="Position.Left" class="!size-3.5 !border-2 !border-white exec-handle" />
              <span class="text-[11px] font-medium text-amber-600">执行</span>
              <Handle id="exec-out" type="source" :position="Position.Right" class="!size-3.5 !border-2 !border-white exec-handle" />
            </div>
            <div class="flex items-center justify-between gap-2 border-b border-border px-3 pb-1.5">
              <span class="truncate text-[13px] font-medium">
                {{ skillOf(nodeProps.data.skillId)?.name ?? '未选择' }}
              </span>
              <button type="button" class="text-muted-foreground transition-colors hover:text-destructive" @click.stop="removeSkillNode(nodeProps.id)">
                <Trash2Icon class="size-3.5" />
              </button>
            </div>

            <div class="flex flex-col">
              <div
                v-for="param in skillOf(nodeProps.data.skillId)?.parameters ?? []"
                :key="param.name"
                class="relative flex items-center gap-2 py-1 pl-6 pr-3"
              >
                <Handle :id="`in:${param.name}`" type="target" :position="Position.Left" class="!size-3 !border-2 !border-white !bg-slate-400" />
                <span class="font-mono text-[13px]">{{ param.name }}</span>
                <span v-if="param.required" class="text-destructive">*</span>
                <Input
                  v-model="nodeProps.data.literals[param.name]"
                  class="h-6 min-w-0 flex-1 px-1.5 text-[11px]"
                  :placeholder="param.defaultValue ?? '字面量'"
                />
              </div>
              <p v-if="!skillOf(nodeProps.data.skillId)?.parameters.length" class="px-6 py-1 text-[11px] text-muted-foreground">无参数</p>
            </div>

            <div class="flex flex-col border-t border-border pt-1">
              <div
                v-for="out in skillOf(nodeProps.data.skillId)?.outputs ?? []"
                :key="out.name"
                class="relative flex items-center justify-end gap-2 py-1 pl-3 pr-5"
              >
                <span class="font-mono text-[13px] text-muted-foreground">{{ out.name }}</span>
                <Handle :id="`out:${out.name}`" type="source" :position="Position.Right" class="!size-3 !border-2 !border-white !bg-emerald-500" />
              </div>
            </div>
          </div>
        </template>

        <!-- 返回节点 -->
        <template #node-composite-return>
          <div class="min-w-[190px] rounded-xl border-2 border-emerald-300 bg-emerald-50 py-2 shadow-sm">
            <!-- 执行槽入口 -->
            <div class="relative mb-2 flex items-center gap-2 border-b border-emerald-200/60 px-3 pb-2 pt-1">
              <Handle id="exec-in" type="target" :position="Position.Left" class="!size-3.5 !border-2 !border-white exec-handle" />
              <span class="text-[11px] font-medium text-amber-600">执行</span>
            </div>
            <div class="mb-1 flex items-center gap-2 px-3">
              <Badge class="bg-emerald-600 text-[10px] text-white">返回</Badge>
            </div>
            <div v-for="f in returnFields" :key="f.name" class="relative flex items-center gap-2 py-1 pl-5 pr-3">
              <Handle :id="`ret:${f.name}`" type="target" :position="Position.Left" class="!size-3 !border-2 !border-white !bg-emerald-600" />
              <span class="font-mono text-[13px]">{{ f.name }}</span>
            </div>
            <p v-if="!returnFields.length" class="px-3 text-[11px] text-muted-foreground">点击节点添加字段</p>
          </div>
        </template>
      </VueFlow>
    </div>

    <div v-if="errors.length" class="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2">
      <p v-for="(e, i) in errors" :key="i" class="text-xs text-destructive">· {{ e }}</p>
    </div>
    <div v-else class="flex items-center gap-1.5 rounded-lg border border-emerald-300/60 bg-emerald-50 px-3 py-2">
      <CheckIcon class="size-3.5 text-emerald-600" />
      <span class="text-xs text-emerald-700">{{ isEditing ? '配置校验通过，可以保存' : '配置校验通过，可以创建' }}</span>
    </div>

    <!-- 节点检查器 -->
    <Sheet v-model:open="inspectorOpen">
      <SheetContent side="right" class="sm:max-w-md p-5">
        <SheetHeader>
          <SheetTitle>
            <template v-if="selectedNode?.type === 'composite-input'">组合入参</template>
            <template v-else-if="selectedNode?.type === 'composite-return'">返回字段</template>
            <template v-else>{{ skillOf(selectedNode?.data?.skillId)?.name ?? '步骤节点' }}</template>
          </SheetTitle>
          <SheetDescription>
            <template v-if="selectedNode?.type === 'composite-input'">这些参数会暴露给 Agent</template>
            <template v-else-if="selectedNode?.type === 'composite-return'">定义组合 Skill 的返回字段</template>
            <template v-else>参数绑定来自连线；未连线的参数使用字面量</template>
          </SheetDescription>
        </SheetHeader>

        <div class="mt-4 flex flex-col gap-3 min-h-0 flex-1 overflow-y-auto pr-1 pb-10">
          <template v-if="selectedNode?.type === 'composite-input'">
            <Button variant="outline" size="sm" class="self-start" @click="addInputParam">
              <PlusIcon />
              添加参数
            </Button>
            <div v-for="p in inputParams" :key="p.id" class="flex flex-col gap-2 rounded-lg border border-border p-3">
              <div class="flex min-w-0 items-center gap-1">
                <span v-if="p.derived" class="shrink-0 rounded bg-sky-100 px-1 text-[10px] font-medium text-sky-700">派生</span>
                <Input v-model="p.name" class="h-8 min-w-0 flex-1 font-mono text-xs" />
                <Button
                  v-if="!p.derived"
                  variant="ghost"
                  size="icon-sm"
                  aria-label="删除"
                  @click="removeInputParam(p.name)"
                >
                  <Trash2Icon />
                </Button>
                <span v-else class="shrink-0 text-[11px] text-muted-foreground" title="派生参数不可删除">
                  <LockIcon class="size-3.5" />
                </span>
              </div>
              <p v-if="p.derived" class="text-[11px] text-muted-foreground">
                由连线自动吸附生成，不可删除；断开连线即可移除
              </p>
              <p v-else class="text-[11px] text-muted-foreground">手动添加，可删除</p>
              <div class="flex items-center gap-2">
                <SelectField v-model="p.type" :options="paramTypeOptions" class="min-w-0 flex-1" />
                <label class="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
                  <Checkbox v-model="p.required" />
                  必填
                </label>
              </div>
              <Input v-model="p.description" class="h-8" placeholder="参数说明（会写进 SKILL.md）" />
            </div>
            <p v-if="!inputParams.length" class="text-xs text-muted-foreground">还没有输入参数</p>
          </template>

          <template v-else-if="selectedNode?.type === 'composite-return'">
            <Button variant="outline" size="sm" class="self-start" @click="addReturnField">
              <PlusIcon />
              添加字段
            </Button>
            <div v-for="f in returnFields" :key="f.name" class="flex flex-col gap-2 rounded-lg border border-border p-3">
              <div class="flex min-w-0 items-center gap-1">
                <span v-if="f.derived" class="shrink-0 rounded bg-emerald-100 px-1 text-[10px] font-medium text-emerald-700">派生</span>
                <Input v-model="f.name" class="h-8 min-w-0 flex-1 font-mono text-xs" />
                <Button variant="ghost" size="icon-sm" aria-label="删除" @click="removeReturnField(f.name)">
                  <Trash2Icon />
                </Button>
              </div>
              <p v-if="f.derived" class="text-[11px] text-muted-foreground">
                由连线自动吸附，来自被连接的 Skill 输出，可删除或改名
              </p>
              <SelectField v-model="f.type" :options="paramTypeOptions" />
              <Input v-model="f.description" class="h-8" placeholder="说明" />
            </div>
            <p v-if="!returnFields.length" class="text-xs text-muted-foreground">还没有返回字段</p>

            <!-- 结束回调：链路结束后按顺序触发 -->
            <div class="mt-2 flex flex-col gap-2 border-t border-border pt-3">
              <p class="text-xs font-medium">结束回调</p>
              <p class="text-[11px] text-muted-foreground">
                编排结束后依次触发；某个回调失败即终止后续，不影响任务状态。
              </p>

              <template v-for="kind in (['on_complete', 'on_error'] as const)" :key="kind">
                <div class="flex items-center justify-between gap-2">
                  <span class="text-xs">
                    {{ kind === 'on_complete' ? '成功时（on_complete）' : '失败时（on_error）' }}
                  </span>
                  <Button variant="ghost" size="sm" @click="addCallback(kind)">
                    <PlusIcon />
                    添加
                  </Button>
                </div>
                <div
                  v-for="(cb, i) in callbacks[kind]"
                  :key="`${kind}-${i}`"
                  class="flex items-center gap-1.5"
                >
                  <SelectField
                    v-model="cb.skillId"
                    :options="callbackSkillOptions"
                    placeholder="选择节点"
                    class="min-w-0 flex-1"
                  />
                  <SelectField
                    v-model="cb.name"
                    :options="callbackNameOptions(cb.skillId, kind)"
                    placeholder="回调"
                    class="w-32"
                  />
                  <Button variant="ghost" size="icon-sm" aria-label="删除" @click="callbacks[kind].splice(i, 1)">
                    <Trash2Icon />
                  </Button>
                </div>
                <p
                  v-if="callbacks[kind].length && !callbackNameOptions(callbacks[kind][0].skillId, kind).length"
                  class="text-[11px] text-muted-foreground"
                >
                  该 Skill 没有实现 {{ kind }}
                </p>
              </template>
            </div>
          </template>

          <template v-else-if="selectedNode?.type === 'composite-skill'">
            <div class="grid gap-1.5">
              <Label>步骤说明</Label>
              <Input v-model="selectedNode.data.note" class="h-8" placeholder="这一步在做什么" />
            </div>

            <Tabs default-value="inputs">
              <TabsList variant="line" class="w-full justify-start">
                <TabsTrigger value="inputs">
                  输入参数
                  <span class="text-xs tabular text-muted-foreground">
                    {{ skillOf(selectedNode.data.skillId)?.parameters.length ?? 0 }}
                  </span>
                </TabsTrigger>
                <TabsTrigger value="outputs">
                  输出参数
                  <span class="text-xs tabular text-muted-foreground">
                    {{ skillOf(selectedNode.data.skillId)?.outputs.length ?? 0 }}
                  </span>
                </TabsTrigger>
              </TabsList>

              <TabsContent value="inputs" class="mt-3 flex flex-col gap-2">
                <div
                  v-for="param in skillOf(selectedNode.data.skillId)?.parameters ?? []"
                  :key="param.name"
                  class="flex flex-col gap-1 rounded-lg border border-border p-3"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <code class="font-mono text-xs">{{ param.name }}</code>
                    <span class="text-xs text-muted-foreground">{{ param.type }}</span>
                    <span v-if="param.required" class="text-xs text-destructive">必填</span>
                  </div>
                  <p v-if="param.description" class="text-[11px] text-muted-foreground">{{ param.description }}</p>
                  <Input
                    v-model="selectedNode.data.literals[param.name]"
                    class="h-8 font-mono text-xs"
                    :placeholder="param.defaultValue ?? '未连线时使用该字面量'"
                  />
                </div>
                <p v-if="!skillOf(selectedNode.data.skillId)?.parameters.length" class="text-xs text-muted-foreground">
                  该 Skill 没有声明输入参数
                </p>
              </TabsContent>

              <TabsContent value="outputs" class="mt-3 flex flex-col gap-2">
                <div
                  v-for="out in skillOf(selectedNode.data.skillId)?.outputs ?? []"
                  :key="out.name"
                  class="flex flex-col gap-1 rounded-lg border border-border p-3"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <code class="font-mono text-xs">{{ out.name }}</code>
                    <span class="text-xs text-muted-foreground">{{ out.type }}</span>
                  </div>
                  <p v-if="out.description" class="text-[11px] text-muted-foreground">{{ out.description }}</p>
                  <p class="text-[11px] text-muted-foreground">
                    绑定方式：从该节点右侧的输出圆点拖到下游参数
                  </p>
                </div>
                <p v-if="!skillOf(selectedNode.data.skillId)?.outputs.length" class="text-xs text-muted-foreground">
                  该 Skill 没有声明输出参数
                </p>
              </TabsContent>
            </Tabs>
          </template>
        </div>
      </SheetContent>
    </Sheet>

    <!-- Skill 选择器 -->
    <Dialog v-model:open="pickerOpen">
      <DialogContent>
        <DialogHeader>
          <DialogTitle>添加 Skill 节点</DialogTitle>
          <DialogDescription>选择一个单点 Skill，添加到画布后即可连线编排。</DialogDescription>
        </DialogHeader>
        <div class="relative">
          <SearchIcon class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input v-model="pickerKeyword" class="h-8 pl-8" placeholder="搜索 Skill 名称或标识" />
        </div>
        <div class="mt-3 max-h-[320px] overflow-y-auto">
          <button
            v-for="s in pickerList"
            :key="s.id"
            type="button"
            class="flex w-full items-center justify-between gap-2 rounded-md px-2 py-2 text-left transition-colors hover:bg-muted"
            @click="addSkillNode(s.id)"
          >
            <span class="min-w-0">
              <span class="block truncate text-sm font-medium">{{ s.name }}</span>
              <span class="block truncate text-xs text-muted-foreground">{{ s.key }} · {{ s.category }}</span>
            </span>
            <PlusIcon class="size-4 shrink-0 text-muted-foreground" />
          </button>
          <p v-if="!pickerList.length" class="py-6 text-center text-xs text-muted-foreground">没有可用的单点 Skill</p>
        </div>
      </DialogContent>
    </Dialog>

    <!-- SKILL.md 预览 -->
    <Sheet v-model:open="previewOpen">
      <SheetContent side="right" class="sm:max-w-2xl p-5">
        <SheetHeader>
          <SheetTitle>SKILL.md 预览</SheetTitle>
          <SheetDescription>由当前画布元数据实时生成，保存后才是正式产物。</SheetDescription>
        </SheetHeader>
        <div class="markdown-body mt-3 max-h-[70vh] overflow-y-auto pr-2 pb-10" v-html="previewMd" />
      </SheetContent>
    </Sheet>

    <!-- 右键菜单（替代浏览器原生菜单） -->
    <Teleport to="body">
      <div
        v-if="ctxMenu"
        class="ctx-menu fixed z-[200] min-w-[176px] rounded-lg border border-border bg-popover p-1 shadow-lg"
        :style="{ left: `${ctxMenu.x}px`, top: `${ctxMenu.y}px` }"
        @click.stop
      >
        <template v-if="ctxMenu.target === 'edge'">
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition-colors hover:bg-muted"
            @click="deleteCtxEdge"
          >
            <Trash2Icon class="size-3.5 text-destructive" />
            删除连线
          </button>
        </template>

        <template v-else-if="ctxMenu.target === 'node'">
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition-colors hover:bg-muted"
            @click="openCtxInspector"
          >
            <PencilIcon class="size-3.5" />
            编辑参数
          </button>
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition-colors hover:bg-muted"
            @click="deleteCtxNode"
          >
            <Trash2Icon class="size-3.5 text-destructive" />
            删除节点
          </button>
        </template>

        <template v-else>
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition-colors hover:bg-muted"
            @click="openCtxPicker"
          >
            <PlusIcon class="size-3.5" />
            添加 Skill 节点
          </button>
        </template>
      </div>
    </Teleport>

    <!-- 参数类型不匹配警告 -->
    <Dialog v-model:open="typeWarnOpen">
      <DialogContent>
        <DialogHeader>
          <DialogTitle>参数类型不匹配</DialogTitle>
          <DialogDescription>
            <p>这条连线两端的参数类型不同：</p>
            <p class="mt-2">
              <code class="rounded bg-muted px-1 py-0.5 font-mono text-xs">{{ typeWarning?.from }}</code>
              <span class="mx-1">→</span>
              <code class="rounded bg-muted px-1 py-0.5 font-mono text-xs">{{ typeWarning?.to }}</code>
            </p>
            <p class="mt-2 text-xs text-muted-foreground">
              类型不一致可能导致运行时转换失败。你仍然可以强制连接，但建议检查是否选错了参数。
            </p>
          </DialogDescription>
        </DialogHeader>
        <div class="flex justify-end gap-2 pt-2">
          <Button class="mr-auto" variant="outline" size="sm" @click="typeWarning = null"><ArrowLeftIcon /></Button>
          <Button size="sm" @click="applyPending">仍然连接</Button>
        </div>
      </DialogContent>
    </Dialog>
  </div>
</template>
