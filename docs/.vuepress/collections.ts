import { defineCollection, defineCollections } from 'vuepress-theme-plume'

/** 指南：带侧边栏的文档集合 */
const guide = defineCollection({
  type: 'doc',
  dir: 'guide',
  linkPrefix: '/guide/',
  title: '指南',
  sidebar: 'auto',
})

export default defineCollections([guide])
