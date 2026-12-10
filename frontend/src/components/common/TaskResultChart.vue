<script setup lang="ts">
/**
 * 任务结果（ECharts）：
 * - 上方三张小卡：成功数 / 成功率 / 失败数
 * - 下方近 7 天成功/失败堆叠柱，带横纵坐标
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useSettingsStore } from '@/stores/settings'

echarts.use([BarChart, TooltipComponent, GridComponent, CanvasRenderer])

const props = defineProps<{
  success: number
  failed: number
  trend: { day: string; success: number; failed: number }[]
}>()

/** 成功=黑，失败=灰；深色模式反色，避免黑柱看不清 */
function barColors(dark: boolean) {
  return dark
    ? { success: '#fafafa', failed: '#71717a' }
    : { success: '#18181b', failed: '#a1a1aa' }
}

const settings = useSettingsStore()
const barEl = ref<HTMLDivElement | null>(null)
let bar: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

const rate = computed(() => {
  const total = props.success + props.failed
  return total ? Math.round((props.success / total) * 100) : 0
})

function palette() {
  const dark =
    typeof document !== 'undefined' && document.documentElement.classList.contains('dark')
  return {
    muted: dark ? '#a1a1aa' : '#71717a',
    ...barColors(dark),
    split: dark ? '#27272a' : '#eeeeef',
    axis: dark ? '#3f3f46' : '#d4d4d8',
  }
}

function renderBar() {
  if (!barEl.value) return
  bar ??= echarts.init(barEl.value)
  const c = palette()

  bar.setOption(
    {
      animationDuration: 600,
      grid: { left: 4, right: 8, top: 12, bottom: 4, containLabel: true },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: {
        type: 'category',
        data: props.trend.map((d) => d.day),
        axisLine: { lineStyle: { color: c.axis } },
        axisTick: { show: false },
        axisLabel: { color: c.muted, fontSize: 9 },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { lineStyle: { color: c.split } },
        axisLabel: { color: c.muted, fontSize: 9 },
      },
      series: [
        {
          name: '成功',
          type: 'bar',
          stack: 'total',
          barWidth: '52%',
          data: props.trend.map((d) => d.success),
          itemStyle: { color: c.success },
        },
        {
          name: '失败',
          type: 'bar',
          stack: 'total',
          data: props.trend.map((d) => d.failed),
          itemStyle: { color: c.failed },
        },
      ],
    },
    true,
  )
}

function resizeAll() {
  bar?.resize()
}

onMounted(() => {
  renderBar()
  window.addEventListener('resize', resizeAll)
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(resizeAll)
    if (barEl.value) observer.observe(barEl.value)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeAll)
  observer?.disconnect()
  observer = null
  bar?.dispose()
  bar = null
})

watch(() => props.trend, renderBar, { deep: true })
watch(
  () => settings.settings.theme,
  () => void nextTick(renderBar),
)
</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-2">
    <!-- 三个小卡片 -->
    <div class="grid shrink-0 grid-cols-3 gap-2">
      <div class="rounded-md border border-border px-2 py-2 text-center">
        <p class="tabular text-lg font-semibold leading-6 text-emerald-600 dark:text-emerald-400">
          {{ success }}
        </p>
        <p class="text-[10px] text-muted-foreground">成功</p>
      </div>
      <div class="rounded-md border border-border px-2 py-2 text-center">
        <p class="tabular text-lg font-semibold leading-6">{{ rate }}%</p>
        <p class="text-[10px] text-muted-foreground">成功率</p>
      </div>
      <div class="rounded-md border border-border px-2 py-2 text-center">
        <p class="tabular text-lg font-semibold leading-6 text-rose-600 dark:text-rose-400">
          {{ failed }}
        </p>
        <p class="text-[10px] text-muted-foreground">失败</p>
      </div>
    </div>

    <!-- 近 7 天柱状图 -->
    <div class="flex min-h-[96px] flex-1 flex-col">
      <span class="mb-1 shrink-0 text-xs font-medium">近 7 天</span>
      <div ref="barEl" class="w-full flex-1" />
    </div>
  </div>
</template>