---
title: 核心概念
createTime: 2026/12/15 10:20:45
permalink: /guide/concepts/
---

# 核心概念

平台把「能力」拆成四层。分清楚它们，配置的时候就不会把东西放错地方。

## 四层结构

```text
Agent  →  Skill  →  Adapter  →  Environment
```

| 层 | 是什么 | 谁维护 |
| --- | --- | --- |
| **Agent** | 真正使用能力的一方（Claude Code、Codex 等） | 平台同步，用户选择 |
| **Skill** | 能力说明书：名称、参数、返回值 | 由代码定义，平台只读 |
| **Adapter** | 能力的实现，一个目录一个 `adapter.py` | 用户编写 |
| **Environment** | Python 解释器与依赖 | 用户在平台登记 |

一句话：**Agent 只知道 Skill，平台知道 Skill 属于哪个 Adapter，Adapter 用哪个解释器跑由 Environment 决定。**

## Skill 只由代码定义

平台**不提供**创建、编辑、删除单个 Skill 的入口。原因很实际：如果界面能改，代码和平台就会不一致，最后没人知道哪个才是真的。

修改 Skill 的方式只有一条：

```text
改 adapter.py  →  Adapter 详情点「更新 Adapter」  →  平台重新读取 @skill
```

平台能改的只有两件事：

- **启用 / 禁用**某个 Skill
- 创建和编辑**组合 Skill**（它不来自代码）

## Adapter 只写一个文件

```text
plugin/<adapter-id>/
├── adapter.py        ← 你写这个
├── skillhub_sdk/     ← 平台生成的 IDE 提示副本，不参与运行
└── workspace/        ← 运行时产物，平台管理
```

不需要 `manifest.json`，不需要 `if __name__ == "__main__"`。目录名就是 Adapter ID。

## 四种接入方式

| 方式 | 适用场景 | 谁来跑 |
| --- | --- | --- |
| **Embedded** | 在 Adapter 进程里直接实现 | 平台 |
| **HTTP Skill** | 调用外部接口，不想自己写 requests | 平台代发请求 |
| **Web 直连** | 已有 Web 服务，愿意嵌入 SDK | 你自己的服务 |
| **Local Script** | 调本机命令行脚本 | 平台调起脚本 |

前两种和第四种都写在 `adapter.py` 里；Web 直连是在你的服务代码里嵌 `skillhub_web`。

## 执行链路

一次调用实际发生的事：

```text
1. Agent 或界面发起调用
2. 平台根据 Skill 找到所属 Adapter
3. 检查：Skill 是否启用、Adapter 是否就绪、参数是否合法
4. 进入该 Adapter 的队列（受并发上限约束）
5. 用 Environment 的解释器执行 adapter.py 里的函数
6. 结果写入任务记录 + 请求级日志
7. 返回给调用方
```

第 2 到第 6 步都不需要你关心，除了第 5 步里的函数体。

## 数据存在哪

| 目录 | 内容 | 谁写 |
| --- | --- | --- |
| `config/` | Adapter 记录、Environment、组合 Skill 定义 | 界面（Host API） |
| `data/tasks/` | 任务记录，按天一个文件 | Controller |
| `data/` | 设备密钥、身份信息 | Controller |
| `plugin/` | Adapter 代码与工作区 | 你 + 平台 |

没有数据库。所有内容都是可直接打开阅读的 JSON / JSONL，备份就是拷目录。
