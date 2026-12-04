<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { Toaster } from '@/components/ui/sonner'
import { useCatalogStore } from '@/stores/catalog'

const catalog = useCatalogStore()

onMounted(() => {
  // 立即加载一次（后端已在线时秒出数据），再启动心跳兜底
  void catalog.loadAll()
  catalog.startHeartbeat()
})

onUnmounted(() => {
  catalog.stopHeartbeat()
})
</script>

<template>
  <RouterView />
  <Toaster position="top-right" :duration="2600" rich-colors close-button />
</template>