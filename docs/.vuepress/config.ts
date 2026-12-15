import { viteBundler } from '@vuepress/bundler-vite'
import { defineUserConfig } from 'vuepress'
import { plumeTheme } from 'vuepress-theme-plume'

export default defineUserConfig({
  lang: 'zh-CN',
  title: 'SkillHub',
  description: '本地 AI Skill 管理平台：用 Adapter 定义能力，用 Skill 描述能力，再同步给各种 Agent。',

  // GitHub Pages: https://popcandier.github.io/SkillHub/
  base: '/SkillHub/',

  head: [
    ['link', { rel: 'icon', href: '/SkillHub/images/logo.svg' }],
  ],

  bundler: viteBundler(),
  shouldPrefetch: false,

  theme: plumeTheme({
    hostname: 'https://popcandier.github.io',
    docsRepo: 'https://github.com/PopCandier/SkillHub',
    docsBranch: 'master',
    docsDir: 'docs',

    editLink: true,
    contributors: false,
    changelog: false,
    lastUpdated: true,
    search: true,
  }),
})
