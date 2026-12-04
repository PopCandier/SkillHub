<script setup lang="ts">
/** Agent：同步启用的 Skill 到各 Agent 的 skill 目录 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { RefreshCwIcon, UploadIcon, Trash2Icon, BotIcon, SearchIcon, PlusIcon, ChevronLeftIcon, ChevronRightIcon } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import PageHeader from '@/components/common/PageHeader.vue'
import { listAgents, syncAgent, unsyncAgent, listInstalled } from '@/lib/agent-api'
import { toast } from 'vue-sonner'

const router = useRouter()
const agents = ref<any[]>([])
const loading = ref(false)
const syncing = ref<Record<string, boolean>>({})

const PAGE_SIZE = 6
const currentPage = ref(1)

const totalPages = computed(() => Math.max(1, Math.ceil(agents.value.length / PAGE_SIZE)))
const pagedAgents = computed(() => {
  const start = (currentPage.value - 1) * PAGE_SIZE
  return agents.value.slice(start, start + PAGE_SIZE)
})

async function load() {
  loading.value = true
  try {
    const [ag, inst] = await Promise.all([listAgents(), listInstalled()])
    agents.value = ag?.agents ?? []
    if (inst?.installed) {
      for (const item of inst.installed) {
        const existing = agents.value.find((a: any) => a.id === item.id)
        if (!existing) {
          agents.value.push({
            ...item,
            kind: 'installed',
            skillDirs: [{ path: item.path || '~/.dsh/skills', default: true }],
          })
        }
      }
    }
  } catch (err) {
    toast.error('加载失败', { description: String(err) })
  } finally {
    loading.value = false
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
      toast.error('同步失败', { description: res.errors?.join('; ') })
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

onMounted(load)
</script>

<template>
  <div class="flex flex-col gap-4">
    <PageHeader title="Agent" description="把启用的 Skill 同步到各 Agent 的 skill 目录，让 Agent 读取 index.json 与 SKILL.md。" />

    <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" size="sm" :disabled="loading" @click="load">
        <RefreshCwIcon :class="loading && 'animate-spin'" />
        刷新
      </Button>
      <Button variant="outline" size="sm" @click="load">
        <SearchIcon />
        探查已安装 Agent
      </Button>
      <Button size="sm" @click="router.push('/agents/create')">
        <PlusIcon />
        自定义 Agent
      </Button>
      <span class="text-xs text-muted-foreground ml-auto">
        共 {{ agents.length }} 个
      </span>
    </div>

    <div v-if="!loading && agents.length === 0" class="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
      还没有 Agent。请确认 Controller 已启动，或点「探查已安装 Agent」。
    </div>

    <template v-else>
      <div class="grid gap-4">
        <Card v-for="agent in pagedAgents" :key="agent.id">
          <CardHeader class="pb-2">
            <div class="flex flex-wrap items-center gap-2">
              <BotIcon class="size-4 text-primary" />
              <CardTitle class="text-base">{{ agent.name }}</CardTitle>
              <Badge variant="secondary">{{ agent.kind === 'preset' ? '预设' : agent.kind === 'installed' ? '已安装' : '自定义' }}</Badge>
              <Badge v-if="agent.integration" variant="outline">{{ agent.integration === 'file' ? '文件目录' : 'HTTP API' }}</Badge>
            </div>
            <CardDescription>
              <template v-if="agent.skillDirs?.length">
                目录：<code class="font-mono text-xs">{{ agent.skillDirs.find((d: any) => d.default)?.path || agent.skillDirs[0]?.path }}</code>
              </template>
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div class="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" :disabled="syncing[agent.id]" @click="doSync(agent.id)">
                <UploadIcon :class="syncing[agent.id] && 'animate-pulse'" />
                同步 Skill
              </Button>
              <Button variant="ghost" size="sm" class="text-destructive" :disabled="syncing[agent.id]" @click="doUnsync(agent.id)">
                <Trash2Icon />
                解除接入
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      <!-- 分页 -->
      <div class="flex items-center justify-center gap-2">
        <Button
          variant="outline"
          size="icon-sm"
          :disabled="currentPage <= 1"
          @click="currentPage--"
        >
          <ChevronLeftIcon />
        </Button>
        <span class="text-sm tabular">
          {{ currentPage }} / {{ totalPages }}
        </span>
        <Button
          variant="outline"
          size="icon-sm"
          :disabled="currentPage >= totalPages"
          @click="currentPage++"
        >
          <ChevronRightIcon />
        </Button>
      </div>
    </template>
  </div>
</template>