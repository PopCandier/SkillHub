---
title: 快速开始
createTime: 2026/12/15 10:20:37
permalink: /guide/quick-start/
---

# 快速开始

这篇文档带你从零跑通一次完整调用：启动平台 → 登记一个 Python 环境 → 创建一个 Adapter → 写一个 Skill → 调用它。

预计 10 分钟。

## 0. 准备环境

需要三样东西：

| 依赖 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.10+ | 平台本身与 Adapter 都运行在 Python 上 |
| Node.js | 20+ | 只用于跑前端界面 |
| 浏览器 | 任意现代浏览器 | 建议 Chrome / Edge |

平台**不依赖数据库**，也不需要 Docker。配置存 JSON，任务记录存 JSONL。

## 1. 获取代码

```bash
git clone https://github.com/PopCandier/SkillHub.git
cd SkillHub
```

目录结构（只列关键部分）：

```text
SkillHub/
├── backend/            # Python Controller
│   ├── main.py         # 入口
│   └── src/
│       ├── skillhub/       # 平台本体
│       └── skillhub_sdk/   # Adapter SDK
├── frontend/           # Vue 3 界面
├── config/             # 平台配置（由界面写入）
├── data/               # 任务记录、工作区
└── plugin/             # Adapter 代码，一个目录一个 Adapter
```

## 2. 启动 Controller

```bash
python backend/main.py
```

看到下面的输出就成功了：

```text
SkillHub Controller  http://127.0.0.1:8300
```

首次启动会做两件事：

1. 在 `data/` 下生成设备密钥与身份文件
2. 打印一个形如 `sk-xxxxxxxx` 的 Agent 令牌

::: tip 这个令牌是什么
它由本机密钥派生，用于 Agent 调用接口的鉴权（`X-SkillHub-Token` 头）。换机器就换令牌，不需要手工配置。
:::

## 3. 启动前端

另开一个终端：

```bash
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173 ，用任意用户名 + 4 位以上密码登录即可（当前是本地模拟登录）。

也可以一条命令同时启动前后端：

```bash
cd frontend
npm run dev:all
```

## 4. 登记一个 Python 环境

左侧菜单 → **Environment** → 新建：

| 字段 | 填什么 |
| --- | --- |
| 名称 | 例如 `local-py311` |
| 解释器路径 | 你的 Python 可执行文件，如 `D:/Python/python.exe` |
| 依赖列表 | 可选，先留空 |

平台会校验这个解释器是否存在、版本是多少。**Adapter 用的是这个解释器，不是启动 Controller 的那个**——所以依赖装在哪个环境里，就选哪个。

## 5. 创建一个 Adapter

菜单 → **Adapter** → 添加 Adapter：

1. 填名称（同时会作为目录名，例如 `my-first`）
2. 选择接入方式：入门先选 **Embedded（进程内实现）**
3. 绑定上一步的 Environment
4. 保存后平台会生成 `plugin/my-first/adapter.py`

## 6. 写第一个 Skill

打开 `plugin/my-first/adapter.py`，把示例函数改成：

```python
from skillhub_sdk import profile, skill


@profile(
    name="my-first",
    description="我的第一个 Adapter",
    version="1.0.0",
    runtime="embedded",
)
def _profile():
    """由 SkillHub 写入，请勿删除。"""
    pass


@skill(
    name="打招呼",
    description="根据名字返回一句问候",
    returns=[{"name": "message", "type": "string", "desc": "问候语"}],
)
def hello(name: str = "world") -> dict:
    """打个招呼。

    :param name: 名字
    """
    return {"message": f"hello {name}"}
```

几个约定：

- **函数名就是 Skill ID**（这里是 `hello`）
- 参数类型与说明从函数签名和 docstring 解析，`:param` 写说明
- 返回值必须是 `dict`
- 不需要写启动代码，平台负责进程、端口与日志

## 7. 刷新并调用

回到平台的 Adapter 详情页，点 **更新 Adapter**（或「刷新」）。

平台会重启 Adapter 进程、重新读取 `@skill`，然后列出 `hello` 这个 Skill。

点进 Skill 详情 → **调用测试** → 参数填 `name=SkillHub` → 发起调用：

```json
{ "message": "hello SkillHub" }
```

同一次调用会出现在 **任务记录** 里，包含参数、返回、耗时与日志。

## 8. 用 Agent 调用（可选）

平台把 Skill 同步给 Agent 后，Agent 就能直接调用。也可以直接用 HTTP：

```bash
# 列出所有启用的 Skill
curl http://127.0.0.1:8300/api/agent/v1/skills \
  -H "X-SkillHub-Token: sk-你的令牌"

# 调用
curl -X POST http://127.0.0.1:8300/api/agent/v1/skills/hello/invoke \
  -H "X-SkillHub-Token: sk-你的令牌" \
  -H "Content-Type: application/json" \
  -d '{"params": {"name": "SkillHub"}}'
```

或者用仓库自带的小工具，它会自动读取本机令牌：

```bash
python backend/tools/call_skill.py hello --param name=SkillHub
```

## 9. 下一步

- [写一个真正有用的 Adapter](/guide/adapter/)：加载模型、读写工作区、调用外部接口
- [理解四层结构](/guide/concepts/)：Agent / Skill / Adapter / Environment 各自负责什么
- [异步与取消](/guide/async/)：长任务不阻塞、可中途停止
- [常见问题](/guide/faq/)：端口占用、依赖找不到、调用失败怎么排查

## 一份最小的心智模型

```text
Agent  →  调用 Skill  →  平台找到 Adapter  →  用 Environment 的解释器跑 adapter.py
```

你写的只有最后一步的文件；前面三步都是平台的事。
