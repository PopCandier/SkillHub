---
title: DOCS
createTime: 2026/12/15 10:34:42
permalink: /ju7njqrl/
---
# SkillHub 文档站

项目欢迎页与使用指南，基于 [VuePress 2](https://v2.vuepress.vuejs.org/) + [vuepress-theme-plume](https://theme-plume.vuejs.press/)。

线上地址：<https://popcandier.github.io/SkillHub/>

## 目录结构

```text
docs/
├── README.md                 # 欢迎页（首页）
├── guide/                    # 指南（自动生成侧边栏）
│   ├── quick-start.md
│   ├── concepts.md
│   ├── adapter.md
│   ├── async.md
│   └── faq.md
└── .vuepress/
    ├── config.ts             # 站点配置（base、bundler、主题）
    ├── plume.config.ts       # 主题配置（导航、社交链接）
    ├── navbar.ts
    ├── collections.ts        # 文档集合（guide 自动侧边栏）
    └── public/images/        # 静态资源（logo、插图）
```

## 本地开发

```bash
cd docs
npm install
npm run docs:dev        # http://localhost:8080
```

## 构建与预览

```bash
npm run docs:build      # 产物在 docs/.vuepress/dist
npm run docs:preview    # 本地起静态服务预览产物
```

## 部署

推送到 `master` 后由 GitHub Actions 自动发布到 GitHub Pages
（`.github/workflows/deploy-docs.yml`）。

`base` 固定为 `/SkillHub/`，如果仓库改名，需要同步修改：

- `docs/.vuepress/config.ts` 的 `base`
- `docs/.vuepress/config.ts` 的 `hostname`
- `docs/.vuepress/navbar.ts` 里的仓库链接

## 依赖版本说明

`package.json` 里锁定了 `vite@8.3.8`（`overrides`）。
原因是 Vite 8.4.x 与主题的 SFC 编译不兼容（`No fs option provided to compileScript`），
升级 Vite 前请先确认这个错误是否已在上游修复。
