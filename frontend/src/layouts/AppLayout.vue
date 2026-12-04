<script setup lang="ts">
import { onMounted } from 'vue'
import { SidebarInset, SidebarProvider } from '@/components/ui/sidebar'
import { useCatalogStore } from '@/stores/catalog'
import AppSidebar from './AppSidebar.vue'
import AppHeader from './AppHeader.vue'

const catalog = useCatalogStore()

onMounted(() => {
  // 真实数据入口：config/ + plugin/ + Python Controller
  void catalog.loadAll()
})
</script>

<template>
  <SidebarProvider>
    <AppSidebar />
    <SidebarInset>
      <AppHeader />
      <div class="flex min-w-0 flex-1 flex-col gap-4 overflow-x-hidden p-4 md:p-6">
        <RouterView v-slot="{ Component }">
          <Transition
            enter-active-class="transition duration-150 ease-out"
            enter-from-class="opacity-0 translate-y-0.5"
            enter-to-class="opacity-100 translate-y-0"
            mode="out-in"
          >
            <component :is="Component" />
          </Transition>
        </RouterView>
      </div>
    </SidebarInset>
  </SidebarProvider>
</template>