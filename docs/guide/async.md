---
title: 异步与取消
createTime: 2026/12/15 10:21:04
permalink: /guide/async/
---

# 异步与取消

耗时较长的能力不该把调用方卡住。平台支持 Skill 级异步，以及三种粒度的取消。

## 声明异步

```python
from skillhub_sdk import skill


@skill(description="生成视频", mode="async", cancellable=True)
def render_video(prompt: str, seconds: int = 10, ctx=None) -> dict:
    """生成一段视频。

    :param prompt: 画面描述
    :param seconds: 时长（秒）
    """
    for _ in range(seconds * 10):
        time.sleep(0.1)
        ctx.check_cancelled()
    return {"path": "/path/to/out.mp4"}
```

| 参数 | 含义 |
| --- | --- |
| `mode="async"` | 调用立即返回任务 ID，后台执行 |
| `cancellable=True` | 声明已实现 `ctx.check_cancelled()` 检查点 |
| `queue_enabled=False` | 队列满时直接拒绝，不排队 |

::: warning 异步只对 Embedded / Local Script 生效
Web 直连与外部 HTTP 的进程不由平台托管，平台无法在后台等待并回收结果，因此仍按同步处理。
:::

## 调用与轮询

```bash
# 发起：立即返回
curl -X POST http://127.0.0.1:8300/api/backend/skills/render_video/invoke \
  -H "Content-Type: application/json" \
  -d '{"adapter_id": "video-demo", "params": {"prompt": "海边日落"}}'
```

```json
{ "ok": true, "async": true, "task_id": "req_1797...", "task": { "status": "pending" } }
```

```bash
# 轮询状态
curl http://127.0.0.1:8300/api/backend/tasks/req_1797...
```

状态依次是 `pending`（排队中）→ `running`（执行中）→ `success` / `failed` / `cancelled`。

::: tip 也可以让它等
请求体加 `"wait": true` 就退化成同步调用，方便脚本里直接拿结果。
:::

## 三种取消

点到哪一层，效果不一样：

| 场景 | 平台做什么 | 需要 Skill 配合 |
| --- | --- | --- |
| 还在排队 | 直接出队，从未开始 | 否 |
| 正在执行 | 置标记 + 通知 Adapter | **是**（要实现检查点） |
| 强制终止 | 杀掉 Adapter 进程 | 否 |

```bash
# 普通取消
curl -X POST http://127.0.0.1:8300/api/backend/tasks/req_xxx/cancel \
  -H "Content-Type: application/json" -d '{}'

# 强制终止（会中断该 Adapter 上所有正在执行的请求）
curl -X POST http://127.0.0.1:8300/api/backend/tasks/req_xxx/cancel \
  -H "Content-Type: application/json" -d '{"force": true}'
```

**为什么执行中需要配合？** Python 无法从外部打断一个正在运行的函数。平台能做的是"不再等待"，只有 Skill 自己在循环里检查，才能真正提前退出：

```python
for item in items:
    do_work(item)
    ctx.check_cancelled()   # 不写这句，就只能等它跑完
```

被取消的任务仍会保留已经产出的 `data`，状态记为 `cancelled`，便于排查。

## 队列与并发

每个 Adapter 有一条 FIFO 队列，容量等于它的**并发上限**（Adapter 详情 → 运行配置，改了要重启 Adapter 生效）。

```bash
curl http://127.0.0.1:8300/api/backend/queue
```

```json
{ "queues": { "video-demo": { "limit": 1, "running": 1, "waiting": ["req_1798..."] } } }
```

- `limit = 1`：完全串行，适合独占 GPU 或模型的能力
- `limit = 4`：最多 4 个同时跑，其余排队
- Skill 自己的 `max_concurrency` 限制它最多占几个槽，避免一个 Skill 吃满

## 生命周期回调

```python
from skillhub_sdk import on_complete, on_error, on_cancel


@on_complete("render_video")
def notify_done(ctx):
    push_to_webhook(ctx.request_id, ctx.res)


@on_error("render_video")
def notify_fail(ctx):
    log_failure(ctx.request_id)


@on_cancel("render_video")
def cleanup(ctx):
    remove_temp_files(ctx.request_id)
```

- 同一个 Skill 可以挂**多个**同种回调，按定义顺序**串行**执行
- 首个失败即终止后续（快速失败）
- 回调失败只记日志，**不改变任务结果**
- 单个回调默认 30 秒超时

## 组合任务里的异步

组合 Skill 整体是异步的（立即返回任务 ID，内部步骤依次同步执行），任务详情能看到「第 2/3 步」的进度。

取消组合任务时，平台会把取消传播到当前正在执行的那个步骤，之后不再启动下一步。
