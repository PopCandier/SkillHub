<script setup lang="ts">
/** Agent：同步启用的 Skill 到各 Agent 的 skill 目录 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import {
  RefreshCwIcon,
  UploadIcon,
  Trash2Icon,
  BotIcon,
  PlusIcon,
  SearchIcon,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import PageHeader from '@/components/common/PageHeader.vue'
import { listAgents, syncAgent, unsyncAgent, listInstalled } from '@/lib/agent-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const agents = ref<any[]>([])
const loading = ref(false)
const probing = ref(false)
const syncing = ref<Record<string, boolean>>({})

/** 分组：预设 / 已安装（本机存在但非预设）/ 自定义 */
const groups = computed(() => {
  const preset = agents.value.filter((a) => a.kind === 'preset')
  const installed = agents.value.filter((a) => a.kind === 'installed')
  const custom = agents.value.filter((a) => a.kind === 'custom')
  return [
    { id: 'preset', label: '预设 Agent', hint: '平台内置的常见 Agent', items: preset },
    { id: 'installed', label: '本机已安装', hint: '探查到本机存在，可直接接入', items: installed },
    { id: 'custom', label: '自定义 Agent', hint: '你自己接入的 Agent', items: custom },
  ].filter((g) => g.items.length > 0)
})

async function load(showToast = true) {
  loading.value = true
  try {
    const [ag, inst] = await Promise.all([
      listAgents().catch(() => null),
      listInstalled().catch(() => null),
    ])
    const list: any[] = ag?.agents ?? []
    // 探查到的已安装 agent 合并（预设里已有的标记 installed）
    for (const item of inst?.installed ?? []) {
      const existing = list.find((a: any) => a.id === item.id)
      if (existing) {
        existing.installed = true
        existing.installPath = item.path
      } else {
        list.push({
          ...item,
          kind: 'installed',
          skillDirs: [{ path: `${item.path}/skills`, default: true }],
        })
      }
    }
    agents.value = list
    if (showToast) {
      if (!ag) {
        toast.error('刷新失败', {
          description: 'Controller 未启动，请先运行 python backend/main.py',
        })
      } else {
        toast.success('已刷新', {
          description: `${list.length} 个 Agent（本机 ${inst?.installed?.length ?? 0} 个）`,
        })
      }
    }
  } catch (err) {
    toast.error('加载失败', { description: String(err) })
  } finally {
    loading.value = false
  }
}

/** 专门探查本机已安装的 Agent（不重新拉取平台列表） */
async function probe() {
  probing.value = true
  try {
    const inst = await listInstalled()
    const found: any[] = inst?.installed ?? []
    // 合并进现有列表
    for (const item of found) {
      const existing = agents.value.find((a: any) => a.id === item.id)
      if (existing) {
        existing.installed = true
        existing.installPath = item.path
      } else {
        agents.value.push({
          ...item,
          kind: 'installed',
          skillDirs: [{ path: `${item.path}/skills`, default: true }],
        })
      }
    }
    if (!found.length) {
      toast.info('未探查到已安装的 Agent', {
        description: '支持 Claude Code / OpenCode / Codex / DeepSeek Harness',
      })
    } else {
      toast.success(`探查到 ${found.length} 个已安装 Agent`, {
        description: found.map((f: any) => f.name).join('、'),
      })
    }
  } catch (err) {
    toast.error('探查失败', { description: String(err) })
  } finally {
    probing.value = false
  }
}

async function doSync(agentId: string) {
  if (syncing.value[agentId]) return
  syncing.value[agentId] = true
  try {
    const res = await syncAgent(agentId)
    if (res.ok) {
      toast.success('同步完成', {
        description: `写入 ${res.synced} 个 skill（索引 ${res.index_count} 条）`,
      })
    } else {
      toast.error('同步失败', { description: (res.errors ?? []).join('; ') || res.error })
    }
  } catch (err) {
    toast.error('同步失败', { description: String(err) })
  } finally {
    syncing.value[agentId] = false
  }
}

async function doUnsync(agentId: string) {
  if (syncing.value[agentId]) return
  syncing.value[agentId] = true
  try {
    const res = await unsyncAgent(agentId)
    if (res.ok) {
      toast.success('已解除接入', { description: `移除 ${res.removed} 个文件` })
    } else {
      toast.error('解除失败', { description: res.error || '未知错误' })
    }
  } catch (err) {
    toast.error('解除失败', { description: String(err) })
  } finally {
    syncing.value[agentId] = false
  }
}

/** 主 skill 目录（默认目录优先） */
function mainDir(agent: any): string {
  const dirs = agent.skillDirs ?? []
  return (dirs.find((d: any) => d.default) ?? dirs[0])?.path ?? '—'
}

onMounted(() => load(false))
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader
      title="Agent"
      description="把启用的 Skill 同步到各 Agent 的 skill 目录，让 Agent 读取 index.json 与 SKILL.md。"
    >
      <template #actions>
        <Button variant="outline" size="sm" :disabled="probing || loading" @click="probe">
          <SearchIcon :class="probing && 'animate-pulse'" />
          {{ probing ? '探查中…' : '探查已安装 Agent' }}
        </Button>
        <Button variant="outline" size="sm" :disabled="loading" @click="load()">
          <RefreshCwIcon :class="loading && 'animate-spin'" />
          刷新
        </Button>
        <Button size="sm" @click="router.push('/agents/create')">
          <PlusIcon />
          自定义 Agent
        </Button>
      </template>
    </PageHeader>

    <div
      v-if="!loading && agents.length === 0"
      class="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground"
    >
      还没有 Agent。请确认 Controller 已启动，或点「刷新」重新探查。
    </div>

    <div v-else class="flex flex-col gap-6">
      <section v-for="group in groups" :key="group.id" class="flex flex-col gap-2">
        <div class="flex items-baseline gap-2">
          <h2 class="text-sm font-medium">{{ group.label }}</h2>
          <span class="text-xs text-muted-foreground">{{ group.hint }}</span>
          <span class="text-xs text-muted-foreground tabular">· {{ group.items.length }}</span>
        </div>

        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <div
            v-for="agent in group.items"
            :key="agent.id"
            class="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 transition-colors hover:border-primary/40"
          >
            <!-- 头部：图标 + 名称 + 徽章 -->
            <div class="flex items-start gap-3">
              <div class="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary/10">
                <BotIcon class="size-4 text-primary" />
              </div>
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-1.5">
                  <p class="truncate text-sm font-medium">{{ agent.name }}</p>
                  <Badge v-if="agent.installed" variant="outline" class="text-[10px]">本机</Badge>
                  <Badge v-if="agent.integration" variant="outline" class="text-[10px]">
                    {{ agent.integration === 'file' ? '文件目录' : 'HTTP API' }}
                  </Badge>
                </div>
                <p class="mt-0.5 truncate text-xs text-muted-foreground" :title="mainDir(agent)">
                  {{ mainDir(agent) }}
                </p>
              </div>
            </div>

            <!-- 操作 -->
            <div class="flex items-center gap-1.5 border-t border-border pt-3">
              <Button
                variant="outline"
                size="sm"
                class="flex-1"
                :disabled="syncing[agent.id]"
                @click="doSync(agent.id)"
              >
                <UploadIcon :class="syncing[agent.id] && 'animate-pulse'" />
                同步 Skill
              </Button>
              <Button
                variant="ghost"
                size="sm"
                class="text-destructive"
                :disabled="syncing[agent.id]"
                @click="doUnsync(agent.id)"
              >
                <Trash2Icon />
                解除
              </Button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>