<script setup lang="ts">
import { onMounted, onUnmounted, watch } from 'vue'
import { Toaster } from '@/components/ui/sonner'
import { useCatalogStore } from '@/stores/catalog'
import { useSettingsStore } from '@/stores/settings'
import { applyTheme } from '@/lib/theme'

const catalog = useCatalogStore()
const settings = useSettingsStore()

watch(
  () => settings.settings.theme,
  (mode) => applyTheme(mode),
  { immediate: true },
)

onMounted(() => {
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