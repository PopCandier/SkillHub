<script setup lang="ts">
/** 通用数据表格：官方 Table + 紧凑分页，插槽 #cell-<key> 自定义单元格 */
import { computed, ref, watch } from 'vue'
import {
  ArrowDownIcon,
  ArrowUpIcon,
  ChevronsUpDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
} from '@lucide/vue'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Skeleton } from '@/components/ui/skeleton'
import { buttonVariants } from '@/components/ui/button'
import EmptyState from '@/components/common/EmptyState.vue'
import type { DataColumn } from '@/components/common/types'
import { cn } from '@/lib/utils'

const props = withDefaults(
  defineProps<{
    columns: DataColumn[]
    rows: Record<string, any>[]
    rowKey: string
    loading?: boolean
    pageSize?: number
    emptyTitle?: string
    emptyDescription?: string
    emptyActionLabel?: string
    class?: string
  }>(),
  { pageSize: 10, loading: false, emptyTitle: '暂无数据' },
)

const emit = defineEmits<{ 'row-click': [Record<string, any>]; 'empty-action': [] }>()

const sortKey = ref<string | null>(null)
const sortDir = ref<'asc' | 'desc'>('asc')
const page = ref(1)

watch(
  () => props.rows.length,
  () => {
    const max = Math.max(1, Math.ceil(props.rows.length / props.pageSize))
    if (page.value > max) page.value = max
  },
)

function toggleSort(col: DataColumn) {
  if (!col.sortable) return
  if (sortKey.value === col.key) sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  else {
    sortKey.value = col.key
    sortDir.value = 'asc'
  }
}

const sortedRows = computed(() => {
  if (!sortKey.value) return props.rows
  const key = sortKey.value
  const dir = sortDir.value === 'asc' ? 1 : -1
  return [...props.rows].sort((a, b) => {
    const av = a[key]
    const bv = b[key]
    if (av == null) return 1
    if (bv == null) return -1
    if (typeof av === 'number' && typeof bv === 'number') return (av - bv) * dir
    return String(av).localeCompare(String(bv), 'zh-CN') * dir
  })
})

const totalPages = computed(() => Math.max(1, Math.ceil(sortedRows.value.length / props.pageSize)))

const pagedRows = computed(() => {
  const start = (page.value - 1) * props.pageSize
  return sortedRows.value.slice(start, start + props.pageSize)
})

const pageNumbers = computed(() => {
  const total = totalPages.value
  const cur = page.value
  if (total <= 5) return Array.from({ length: total }, (_, i) => i + 1)
  const list: number[] = [1]
  if (cur > 3) list.push(-1)
  for (let i = Math.max(2, cur - 1); i <= Math.min(total - 1, cur + 1); i++) list.push(i)
  if (cur < total - 2) list.push(-1)
  list.push(total)
  return list
})

const rangeText = computed(() => {
  if (!props.rows.length) return '0 条'
  const from = (page.value - 1) * props.pageSize + 1
  const to = Math.min(props.rows.length, page.value * props.pageSize)
  return `${from}-${to} / 共 ${props.rows.length} 条`
})
</script>

<template>
  <div :class="cn('flex flex-col gap-3', props.class)">
    <div class="overflow-x-auto rounded-lg border border-border">
      <Table class="min-w-[720px]">
        <TableHeader>
          <TableRow class="hover:bg-transparent">
            <TableHead
              v-for="col in props.columns"
              :key="col.key"
              :style="col.width ? { width: col.width } : undefined"
              :class="
                cn(
                  col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left',
                  col.sortable && 'cursor-pointer select-none',
                )
              "
              @click="toggleSort(col)"
            >
              <span
                :class="
                  cn(
                    'inline-flex items-center gap-1',
                    col.align === 'right' && 'flex-row-reverse',
                    col.align === 'center' && 'justify-center',
                  )
                "
              >
                {{ col.label }}
                <template v-if="col.sortable">
                  <ArrowUpIcon v-if="sortKey === col.key && sortDir === 'asc'" class="size-3" />
                  <ArrowDownIcon v-else-if="sortKey === col.key && sortDir === 'desc'" class="size-3" />
                  <ChevronsUpDownIcon v-else class="size-3 opacity-40" />
                </template>
              </span>
            </TableHead>
          </TableRow>
        </TableHeader>

        <TableBody>
          <template v-if="props.loading">
            <TableRow v-for="i in 5" :key="'sk' + i" class="hover:bg-transparent">
              <TableCell v-for="col in props.columns" :key="col.key">
                <Skeleton class="h-4" :style="{ width: `${50 + ((i * 7 + col.key.length * 5) % 40)}%` }" />
              </TableCell>
            </TableRow>
          </template>

          <template v-else-if="pagedRows.length">
            <TableRow
              v-for="row in pagedRows"
              :key="row[props.rowKey]"
              class="cursor-pointer"
              @click="emit('row-click', row)"
            >
              <TableCell
                v-for="col in props.columns"
                :key="col.key"
                :class="
                  cn(
                    col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left',
                    col.wrap ? 'whitespace-normal' : 'whitespace-nowrap',
                  )
                "
              >
                <slot :name="`cell-${col.key}`" :row="row" :value="row[col.key]">
                  {{ row[col.key] ?? '—' }}
                </slot>
              </TableCell>
            </TableRow>
          </template>

          <TableRow v-else class="hover:bg-transparent">
            <TableCell :colspan="props.columns.length" class="p-0">
              <EmptyState
                :title="props.emptyTitle"
                :description="props.emptyDescription"
                :action-label="props.emptyActionLabel"
                @action="emit('empty-action')"
              />
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </div>

    <div v-if="props.rows.length > props.pageSize" class="flex items-center justify-between">
      <p class="text-xs text-muted-foreground">{{ rangeText }}</p>

      <div class="flex items-center gap-1">
        <button
          type="button"
          :class="cn(buttonVariants({ variant: 'ghost', size: 'icon-sm' }))"
          :disabled="page <= 1"
          aria-label="上一页"
          @click="page > 1 && page--"
        >
          <ChevronLeftIcon />
        </button>

        <template v-for="(n, i) in pageNumbers" :key="i">
          <span v-if="n === -1" class="px-1 text-xs text-muted-foreground">…</span>
          <button
            v-else
            type="button"
            :class="cn(buttonVariants({ variant: n === page ? 'outline' : 'ghost', size: 'icon-sm' }), 'tabular')"
            @click="page = n"
          >
            {{ n }}
          </button>
        </template>

        <button
          type="button"
          :class="cn(buttonVariants({ variant: 'ghost', size: 'icon-sm' }))"
          :disabled="page >= totalPages"
          aria-label="下一页"
          @click="page < totalPages && page++"
        >
          <ChevronRightIcon />
        </button>
      </div>
    </div>
  </div>
</template>
