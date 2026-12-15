---
title: 常见问题
createTime: 2026/12/15 10:21:12
permalink: /guide/faq/
---

# 常见问题

## 启动与端口

### 端口 8300 被占用

```bash
# 看谁占着
netstat -ano | findstr :8300        # Windows
lsof -i :8300                       # macOS / Linux
```

平台启动时会先探测端口，被占用会直接报错而不是静默换端口。关掉占用进程再启动。

### 改了代码没生效

Controller 的代码改动需要重启 `python backend/main.py`；`frontend/server/` 下的 Host API 改动需要重启 dev server。

Adapter 的代码改动**不需要**重启 Controller，在 Adapter 详情点「更新 Adapter」即可。

## 依赖与环境

### ModuleNotFoundError

Adapter 用的是 **Environment 里登记的解释器**，不是启动 Controller 的那个。检查：

1. Adapter 详情 → 是否绑定了 Environment
2. Environment → 解释器路径是否正确
3. 依赖是否装在这个解释器里：`D:/Python/python.exe -m pip list`

### 没绑定 Environment 能不能跑

Embedded 需要绑定；`local_script` 不需要，它直接用 Controller 自己的解释器。未绑定且没有 `SKILLHUB_PYTHON` 环境变量时会明确报错。

### 换机器后 Adapter 起不来

`config/adapters/*.json` 里可能记着旧机器的绝对路径。重新绑定 Environment 即可；`@profile` 会从代码里重新解析。

## 调用与任务

### 调用失败，错误在哪看

**任务记录 → 选当天 → 点开那条任务**。里面有三层信息：

1. 错误信息（真实异常，例如 `FileNotFoundError: 图片不存在：xxx`）
2. 执行日志（本次调用的进程输出）
3. 请求参数与返回

进程级日志在 `plugin/<adapter>/logs/adapter-YYYY-MM-DD.log`。

### 文件参数传什么路径

传**绝对路径**。Skill 与平台同机同用户，可以直接访问任意路径；相对路径会因工作目录不同而解析失败。

### 任务记录为什么只有一天

记录按天分文件保存，界面一次看一天。历史保留天数在「系统设置 → 平台限制」里配置（默认 7 天），过期的整天文件会被自动清理。

### 服务重启后正在跑的任务

Controller 启动时会把残留的 `pending` / `running` 记录标记为失败，并提示「任务被中断」，可以在任务详情里手动重跑。

## Skill 与组合

### 为什么不能编辑 Skill

Skill 的元数据由 `adapter.py` 里的 `@skill` 决定，是唯一可信源。如果界面也能改，代码和平台就会冲突。所以修改入口只有一个：改代码 → 刷新。

### 组合 Skill 没有 Adapter

组合是平台编排出来的，本身不绑定 Adapter。它的工作区在 `plugin/_composite/<skill-id>/workspace/`，删除组合时一并清理。

### 组合里的步骤能异步吗

不能。链路需要上一步的返回值才能继续，所以组合内部步骤一律同步执行；异步只作用于"单独调用某个 Skill"。

## Agent 接入

### 令牌从哪来

平台首次启动时由本机密钥派生，打印在控制台。也可以在「系统设置 → 设备与授权」里查看或轮换。

令牌存在 `data/secret.key` 里参与运算，**这不是一个安全沙箱**——本机能读到密钥的人就能算出令牌。它防的是误用，不是本地攻击。

### Agent 调用报 401

请求缺少或错误的 `X-SkillHub-Token`。`/api/agent/v1/health` 不需要令牌，其余接口都需要。

### 同步到 Agent 后 Skill 没更新

Adapter 刷新后平台会自动同步；如果手动改过 Agent 目录，再点一次「同步」即可。平台只清理自己写入的文件，不会动用户自己的内容。
