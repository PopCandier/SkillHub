<script setup lang="ts">
import { computed } from 'vue'
import { renderMarkdown } from '@/lib/markdown'

const props = defineProps<{ source: string }>()

const html = computed(() => renderMarkdown(props.source))
</script>

<template>
  <div class="md-body" v-html="html" />
</template>

<style scoped>
.md-body {
  font-size: 0.875rem;
  line-height: 1.7;
  color: var(--foreground, #111);
}
.md-body :deep(h1),
.md-body :deep(h2),
.md-body :deep(h3),
.md-body :deep(h4) {
  font-weight: 600;
  line-height: 1.35;
  margin: 1.4em 0 0.6em;
  scroll-margin-top: 1rem;
}
.md-body :deep(h1) {
  font-size: 1.5rem;
  margin-top: 0;
  padding-bottom: 0.4rem;
  border-bottom: 1px solid var(--border, #e5e7eb);
}
.md-body :deep(h2) {
  font-size: 1.15rem;
}
.md-body :deep(h3) {
  font-size: 1rem;
}
.md-body :deep(h4) {
  font-size: 0.95rem;
  color: var(--muted-foreground, #6b7280);
}
.md-body :deep(p) {
  margin: 0.7em 0;
}
.md-body :deep(a) {
  color: var(--primary, #2563eb);
  text-decoration: underline;
  text-underline-offset: 2px;
}
.md-body :deep(strong) {
  font-weight: 600;
}
.md-body :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.82em;
  padding: 0.12em 0.35em;
  border-radius: 4px;
  background: var(--muted, #f3f4f6);
  color: var(--foreground, #111);
}
.md-body :deep(.md-code) {
  position: relative;
  margin: 0.9em 0;
  padding: 1.6rem 1rem 1rem;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 8px;
  background: var(--muted, #f6f7f9);
  color: var(--foreground, #111);
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.6;
}
.md-body :deep(.md-code code) {
  background: transparent;
  color: inherit;
  padding: 0;
  font-size: inherit;
  white-space: pre;
}
.md-body :deep(.md-code::before) {
  content: attr(data-lang);
  position: absolute;
  top: 0.35rem;
  left: 0.75rem;
  font-size: 0.65rem;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--muted-foreground, #6b7280);
}
/* 语法高亮（与 index.css 同一套配色） */
.md-body :deep(.tok-kw) { color: oklch(0.52 0.19 300); }
.md-body :deep(.tok-str) { color: oklch(0.53 0.13 145); }
.md-body :deep(.tok-com) { color: oklch(0.62 0.01 260); font-style: italic; }
.md-body :deep(.tok-num) { color: oklch(0.55 0.15 55); }
.md-body :deep(.tok-fn) { color: oklch(0.52 0.17 255); }
.md-body :deep(.tok-var) { color: oklch(0.55 0.18 25); }
.md-body :deep(.tok-key) { color: oklch(0.45 0.06 240); }
.dark .md-body :deep(.tok-kw) { color: oklch(0.78 0.14 305); }
.dark .md-body :deep(.tok-str) { color: oklch(0.8 0.12 145); }
.dark .md-body :deep(.tok-com) { color: oklch(0.6 0.01 260); }
.dark .md-body :deep(.tok-num) { color: oklch(0.82 0.13 70); }
.dark .md-body :deep(.tok-fn) { color: oklch(0.78 0.12 250); }
.dark .md-body :deep(.tok-var) { color: oklch(0.8 0.12 25); }
.dark .md-body :deep(.tok-key) { color: oklch(0.82 0.05 240); }
.md-body :deep(.md-table-wrap) {
  margin: 0.9em 0;
  overflow-x: auto;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 8px;
}
.md-body :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.82rem;
}
.md-body :deep(.md-table th) {
  text-align: left;
  font-weight: 600;
  background: var(--muted, #f9fafb);
  padding: 0.5rem 0.75rem;
  border-bottom: 1px solid var(--border, #e5e7eb);
  white-space: nowrap;
}
.md-body :deep(.md-table td) {
  padding: 0.5rem 0.75rem;
  border-bottom: 1px solid var(--border, #f3f4f6);
  vertical-align: top;
}
.md-body :deep(.md-table tr:last-child td) {
  border-bottom: none;
}
.md-body :deep(.md-ul),
.md-body :deep(.md-ol) {
  margin: 0.7em 0;
  padding-left: 1.4em;
}
.md-body :deep(.md-ul) {
  list-style: disc;
}
.md-body :deep(.md-ol) {
  list-style: decimal;
}
.md-body :deep(.md-ul li),
.md-body :deep(.md-ol li) {
  margin: 0.3em 0;
}
.md-body :deep(.md-quote) {
  margin: 0.9em 0;
  padding: 0.5rem 0.9rem;
  border-left: 3px solid var(--primary, #2563eb);
  background: var(--muted, #f9fafb);
  color: var(--muted-foreground, #4b5563);
  border-radius: 0 6px 6px 0;
}
.md-body :deep(.md-hr) {
  margin: 1.4em 0;
  border: none;
  border-top: 1px solid var(--border, #e5e7eb);
}
</style>