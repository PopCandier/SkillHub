# SkillHub Backend（Controller + Adapter SDK）

只依赖 **Python 标准库**（3.10+），不需要 pip install 任何东西。

```
backend/
├── main.py                      # 启动入口
├── src/
│   ├── skillhub_sdk/            # Adapter 侧 SDK：装饰器 / 协议 / HTTP runner
│   └── skillhub/
│       ├── controller/          # 发现 plugin、拉起进程、刷新、转发调用
│       └── web/index.html       # Adapter Lab（免构建调试台）
├── tests/
│   ├── test_protocol.py         # 协议单测
│   └── fixtures/ocr/            # 冒烟专用的 OCR adapter（不在 plugin/ 里）
└── tools/smoke.py               # 端到端冒烟
```

## 启动

```powershell
python backend/main.py            # http://127.0.0.1:8300
python backend/main.py --lab      # 额外提供 / 上的 Adapter Lab 调试页
python backend/main.py --doctor   # 只检查 plugin/ 与解释器解析
python backend/main.py --port 8310
```

> `/api/backend/*` 是前端调用的入口；`/` 调试页默认关闭（`--lab` 才开）。

## 端到端冒烟

```powershell
python backend/tools/smoke.py
# [2/9] adapters    ['ocr']  (fixtures)
# [3/9] start       python=...\local-ocr\python.exe (SKILLHUB_PYTHON)
# [5/9] invoke      blocks=18 1275ms
# [6/9] refresh#1   diff={'added': ['image_ocr'], ...}
# [7/9] refresh#2   diff={}  ← 无更新
# [9/9] stop        status=stopped
```

冒烟使用 `backend/tests/fixtures/` 作为 plugin 目录，**不会往 `plugin/` 里写任何东西**。

## 用户写 Adapter 只要一个文件

`plugin/<id>/adapter.py`（目录名 = adapter id，没有 manifest）：

```python
from skillhub_sdk import ImagePath, profile, skill, health, startup

@profile(name="image-ocr", description="本地 OCR", version="1.0.0",
         runtime="embedded", python="3.11")
def _profile():
    """由 SkillHub 写入，请勿删除。"""
    pass

_engine = None

@startup
def load():
    global _engine
    from rapidocr import RapidOCR
    _engine = RapidOCR()

@health
def check():
    return {"ready": _engine is not None}

@skill(name="图片文字识别", description="识别图片中的文字",
       returns={"text": "string", "blocks": "array"})
def image_ocr(image_path: ImagePath) -> dict:
    result = _engine(str(image_path))
    return {"text": "\n".join(result.txts or []), "blocks": [...]}
```

`@profile` 只记录 UI 需要的基本信息；**解释器与依赖归 Environment**。拷贝别人的 `plugin/<id>/` 过来时，
Controller 会用 AST 静态解析 profile，列表显示「待绑定环境」，在详情页选一个本机 Environment 即可。

- 装饰器：`@skill` / `@health` / `@startup` / `@shutdown`
- 入参来自函数签名：`str/int/float/bool/list/dict`、`ImagePath`、`FilePath`；无默认值 = 必填
- **参数说明写在 docstring 里**（两种写法都支持，装饰器 `params=` 优先级更高）：

```python
@skill(
    name="图片文字识别",
    description="识别图片中的文字",
    returns=[
        {"name": "text", "type": "string", "desc": "整图文本"},
        {"name": "blocks", "type": "array", "desc": "逐块结果"},
    ],
)
def image_ocr(image_path: ImagePath, lang: str = "ch") -> dict:
    """识别本地图片中的文字。

    :param image_path: 待识别的图片绝对路径
    :param lang: 语言提示
    :return: text / blocks
    """
    ...
```

Google 风格同样支持：

```python
def image_ocr(image_path: ImagePath) -> dict:
    """识别图片。

    Args:
        image_path (ImagePath): 图片路径
    """
```

- `returns` 支持两种写法：
  - `{"text": "string"}`（字段→类型）
  - `[{"name": "text", "type": "string", "desc": "整图文本"}]`（推荐，能写说明）
- 返回值必须是 `dict`；不写 `returns` 时退化为 `result: object`
- **不写启动代码**：平台执行 `python -m skillhub_sdk.runner --adapter-dir plugin/<id>`

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/backend/health` | 服务信息、工作区、示例图片 |
| GET | `/api/backend/adapters` | plugin/ 下的 adapter（状态/端口/python/skills 快照） |
| POST | `/api/backend/adapters/{id}/start` | 拉起进程并等到 `runtime=ready` |
| POST | `/api/backend/adapters/{id}/stop` | 优雅停止 |
| POST | `/api/backend/adapters/{id}/refresh` | 重启 + 重新 import + 返回 `diff` |
| GET | `/api/backend/adapters/{id}/skills` | 实时读取 Skill 元数据 |
| GET | `/api/backend/adapters/{id}/skill-md` | 元数据 → SKILL.md |
| GET | `/api/backend/adapters/{id}/logs` | 进程日志尾部 |
| POST | `/api/backend/skills/{skill}/invoke` | `{adapter_id, params, wait?}` → Envelope + 任务（异步 Skill 返回 `task_id`） |
| POST | `/api/backend/skills/{id}/composite` | `{params, skillMap, wait?}` → 组合顺序执行（`wait=false` 立即返回任务） |
| GET | `/api/backend/tasks?day=YYYY-MM-DD` | 当天的任务记录（一天一个文件） |
| GET | `/api/backend/tasks/{id}` | 单个任务（步骤可能跨天） |
| POST | `/api/backend/tasks/{id}/cancel` | `{force?}` 取消任务；`force` 终止 Adapter 进程 |
| POST | `/api/backend/tasks/{id}/retry` | 用原参数重跑为新任务 |
| GET | `/api/backend/queue` | 每个 adapter 的并发上限 / 正在跑 / 排队中 |
| GET | `/api/backend/tasks-interrupted` | 上次进程中断、已标记失败的任务 |

Adapter 侧协议：`/v1/health`、`/v1/metadata`、`/v1/skills`、`/v1/skills/{id}/validate`、`/v1/skills/{id}/execute`、`/v1/shutdown`、`/v1/cancel`、`/v1/callbacks/invoke`。

## 解释器解析

1. `config/adapters/<记录>.json` 的 `environmentId`（UI 创建时写入）
2. 环境变量 `SKILLHUB_PYTHON`
3. 兜底 `sys.executable`（会打警告，通常找不到依赖）

## 刷新语义

`refresh` = 停进程 → 用同一 Environment 重新拉起 → 重新 import `adapter.py` → 读取 `@skill`。
返回 `diff: {added, removed, changed}`，前端据此提示“更新了什么 / 无更新”；失败时旧快照保留。

## 约定

- Controller 只读 `config/`（Node 是唯一写者），写 `data/`、`plugin/<id>/logs/` 与工作区。
- adapter 之间不互相调用；组合编排只在 Controller 里做。
- 孤儿进程防护：Controller 启动时传 `--parent-pid`，adapter 每 2s 检查父进程，父死即退。

## 异步、队列与取消

**声明**（写在 `adapter.py` 里，是 Skill 元数据的唯一来源）：

```python
@skill(description="慢任务", mode="async", cancellable=True)
def slow_task(seconds: int = 10, ctx=None) -> dict:
    started = time.time()
    while time.time() - started < seconds:
        time.sleep(0.2)
        ctx.check_cancelled()      # 平台取消时抛 Cancelled，函数尽快退出
    return {"elapsed": round(time.time() - started, 2)}
```

- `mode="async"`：调用立即返回 `task_id`，后台执行。**仅 `embedded` / `local_script` 生效**，
  其它接入方式仍同步（平台管不到外部服务的进程）。
- `cancellable=True`：声明已实现 `ctx.check_cancelled()` 检查点。不声明也能取消，
  只是平台只能停止等待，后台仍会跑完。
- `queue_enabled=False`：队列满时直接拒绝，不排队。

**队列**：每个 Adapter 一条 FIFO 队列，容量 = Adapter 的 `max_concurrency`
（界面「运行配置」可改，**重启 Adapter 后生效**）。同一 Adapter 的请求共享这些槽位，
`skill` 自己的 `max_concurrency` 限制它最多占几个槽。

**取消三档**：

1. 还在排队 → 直接出队，不执行
2. 执行中 → 置标记并调用 adapter 的 `/v1/cancel`；skill 在 `check_cancelled()` 处退出
3. `force: true` → 终止 Adapter 进程，其上**所有**请求一起失败（界面有风险提示）

被取消的任务保留已产出的 `data`，状态记 `cancelled`。

**组合里的取消**：取消组合任务会同时取消当前正在执行的步骤；该步骤返回后不再启动下一步，
组合终态记 `cancelled`。

**重启恢复**：Controller 启动时把残留的 `pending` / `running` 记录标为 `failed`
（错误写「Controller 重启，任务被中断」），界面提示后可按需「重新执行」。

## 生命周期回调与 ctx

```python
from skillhub_sdk import on_complete, on_error, on_cancel

@on_complete("slow_task")
def after(ctx):
    print(ctx.request_id, ctx.res, ctx.is_composite())

@on_complete("slow_task")      # 同一个 Skill 可以挂多个，按定义顺序串行
def after2(ctx):
    ...
```

- 三个装饰器分别对应 成功 / 失败 / 被取消
- 多个回调**串行**执行，首个失败即终止后续，只记日志，**不改变任务结果**
- 单个回调默认 30 秒超时（`--callback-timeout`）

`ctx` 是一次执行的临时上下文，随任务创建和销毁，**不落盘、不往返**：

| 成员 | 说明 |
| --- | --- |
| `ctx.res` | 已完成步骤的返回 `[{step, skill, data}]`（组合时由平台累积） |
| `ctx.vars` / `set` / `get` | 本次执行的便签 |
| `ctx.result(step_id)` | 按步骤 id 取返回 |
| `ctx.is_composite()` | true = 由组合编排触发 |
| `ctx.check_cancelled()` | 取消检查点，被取消时抛 `Cancelled` |

Skill 函数声明了 `ctx` 参数就会自动注入，不需要在元数据里声明，也不会出现在 Agent 可见的参数表里。

## 未实现

- 组合 Skill 的 Agent 介入（checkpoint）：链路中间的暂停 / 恢复，依赖任务状态机，设计待定
- Web direct 接入的日志：直连外部 HTTP 服务时没有本地进程，抓不到 stdout/stderr

## 上传

`POST /api/backend/adapters/{id}/upload`，body：`{"filename": "a.png", "data_base64": "...", "path": "input"}`。
把界面选中的文件写进工作区（`path` 为相对目录，默认根目录），重名自动加 `-1`，
上限取 `config/platform.json` 的 `attachmentMaxMb`。返回 `{ok, name, path, absPath, size, usageBytes}`，
`path` 供界面展示，`absPath` 直接作为 Skill 参数使用（执行一律传绝对路径）。

## 组合 Skill

`POST /api/backend/skills/{id}/composite`，body：`{"params": {...}, "skillMap": {"<画布skill.id>": "<skill.key>"}, "wait": true}`。
后端读 `config/skills/{id}.json`，按 `steps` 顺序调用各单点 Skill，绑定 `$input.*` / `$steps.<步骤>.data.*` / 字面量，
返回映射后的 `data`；任一步失败即整体失败并带步骤编号。
每次组合调用只落一条组合任务（`type: composite`），`steps` 记录链路与子任务 id，失败也写。
接口失败时仍返回 200，用 `envelope.success` / `envelope.error` 表达结果。
`wait=false` 时立即返回任务（`task_id`），前端轮询 `/tasks/<id>` 查看步骤进度；组合内部的步骤一律同步执行。
结束节点配置的回调写在 `callbacks: {on_complete: [...], on_error: [...]}`，编排结束后按序触发。

组合没有 Adapter，但有独立工作区 `plugin/_composite/<skill-id>/workspace/{input,output,logs}`：

| 接口 | 说明 |
|---|---|
| `GET /api/backend/composites/{id}/workspace?path=` | 列目录（含占用大小与预览上限） |
| `GET /api/backend/composites/{id}/workspace-file?path=` | 读单个文件 |
| `POST /api/backend/composites/{id}/workspace-delete` | body `{"paths": [...]}`，删除 |
| `POST /api/backend/composites/{id}/upload` | 同 Adapter 上传 |
| `POST /api/backend/composites/{id}/workspace-purge` | 删除整个组合工作区（删除 Skill 时调用） |