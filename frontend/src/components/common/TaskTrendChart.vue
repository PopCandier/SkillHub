<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'

echarts.use([LineChart, GridComponent, TooltipComponent, SVGRenderer])

const props = defineProps<{ data: { day: string; count: number }[]; height?: string }>()

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

function render() {
  if (!el.value) return
  chart = echarts.init(el.value, undefined, { renderer: 'svg' })
  chart.setOption({
    grid: { top: 8, right: 8, bottom: 18, left: 8 },
    xAxis: {
      type: 'category',
      data: props.data.map((d) => d.day),
      axisLine: { lineStyle: { color: '#e5e5e5' } },
      axisTick: { show: false },
      axisLabel: { color: '#737373', fontSize: 10 },
    },
    yAxis: { type: 'value', show: false },
    tooltip: {
      trigger: 'axis',
      textStyle: { fontSize: 11 },
      formatter: (p: any) => `${p[0].axisValue}：${p[0].data} 个任务`,
    },
    series: [
      {
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 4,
        data: props.data.map((d) => d.count),
        itemStyle: { color: '#171717' },
        lineStyle: { width: 1.5, color: '#171717' },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(23,23,23,0.12)' },
            { offset: 1, color: 'rgba(23,23,23,0)' },
          ]),
        },
      },
    ],
  })
}

const onResize = () => chart?.resize()

onMounted(() => {
  render()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart?.dispose()
})
</script>

<template>
  <div ref="el" :style="{ height: props.height ?? '96px', width: '100%' }" />
</template>
