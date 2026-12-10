<script setup lang="ts">
/** Gitee 图标（红底白色 G 标记） */
withDefaults(defineProps<{ size?: number }>(), { size: 16 })
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <rect width="24" height="24" rx="5" fill="#C71D23" />
    <path
      d="M15.6 12.9h-4.2a.9.9 0 0 0-.66.28l-1.1 1.1a.9.9 0 0 0 .63 1.54h2.4c-1.03 1.6-2.44 2.6-4.2 2.93-2.5.48-4.4-1.36-3.9-3.9.4-2.1 2.1-3.83 4.2-4.24.86-.17 1.66-.1 2.36.18l1.4-1.4a.9.9 0 0 0-.24-1.66 6.6 6.6 0 0 0-4.6.24c-3.5 1.3-5.9 4.5-5.4 8.1.4 3 3 5.1 6 5.1 3.6 0 6.6-2.7 7.4-6.2l.4-1.86a.9.9 0 0 0-.88-1.1Z"
      fill="#fff"
    />
  </svg>
</template>