<script setup lang="ts">
/**
 * 品牌图标：与 public/favicon.svg 同一图形（中心节点 + 四个卫星节点）。
 * tone="brand" 用蓝紫渐变；tone="mono" 跟随当前文字颜色。
 */
withDefaults(
  defineProps<{
    size?: number
    tone?: 'brand' | 'mono'
    /** brand 模式下的圆角背景 */
    boxed?: boolean
  }>(),
  { size: 32, tone: 'brand', boxed: false },
)

const GRADIENT_ID = `brand-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center justify-center"
    :class="boxed && 'rounded-lg bg-primary text-primary-foreground'"
    :style="boxed ? { width: `${size}px`, height: `${size}px` } : undefined"
  >
    <svg
      :width="size"
      :height="size"
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <defs v-if="tone === 'brand'">
        <linearGradient :id="GRADIENT_ID" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#2563EB" />
          <stop offset="55%" stop-color="#6366F1" />
          <stop offset="100%" stop-color="#8B5CF6" />
        </linearGradient>
      </defs>

      <rect
        v-if="tone === 'brand'"
        width="32"
        height="32"
        rx="8"
        :fill="`url(#${GRADIENT_ID})`"
      />

      <g
        :stroke="tone === 'brand' ? '#ffffff' : 'currentColor'"
        :stroke-opacity="tone === 'brand' ? 0.6 : 0.45"
        stroke-width="1.4"
        fill="none"
      >
        <line x1="16" y1="16" x2="8" y2="8" />
        <line x1="16" y1="16" x2="24" y2="8" />
        <line x1="16" y1="16" x2="8" y2="24" />
        <line x1="16" y1="16" x2="24" y2="24" />
      </g>

      <g :fill="tone === 'brand' ? '#ffffff' : 'currentColor'">
        <circle cx="16" cy="16" r="3.4" />
        <circle cx="8" cy="8" r="2.2" :fill-opacity="tone === 'brand' ? 0.8 : 0.6" />
        <circle cx="24" cy="8" r="2.2" :fill-opacity="tone === 'brand' ? 0.8 : 0.6" />
        <circle cx="8" cy="24" r="2.2" :fill-opacity="tone === 'brand' ? 0.8 : 0.6" />
        <circle cx="24" cy="24" r="2.2" :fill-opacity="tone === 'brand' ? 0.8 : 0.6" />
      </g>
    </svg>
  </span>
</template>