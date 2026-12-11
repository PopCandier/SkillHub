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
| POST | `/api/backend/skills/{skill}/invoke` | `{adapter_id, params}` → Envelope + 任务 |
| POST | `/api/backend/skills/{id}/composite` | `{params, skillMap}` → 组合 Skill 顺序执行 |
| GET | `/api/backend/tasks?limit=200` | `data/tasks.jsonl` + 内存任务 |

Adapter 侧协议：`/v1/health`、`/v1/metadata`、`/v1/skills`、`/v1/skills/{id}/validate`、`/v1/skills/{id}/execute`、`/v1/shutdown`。

## 解释器解析

1. `config/adapters/<记录>.json` 的 `environmentId`（UI 创建时写入）
2. 环境变量 `SKILLHUB_PYTHON`
3. 兜底 `sys.executable`（会打警告，通常找不到依赖）

## 刷新语义

`refresh` = 停进程 → 用同一 Environment 重新拉起 → 重新 import `adapter.py` → 读取 `@skill`。
返回 `diff: {added, removed, changed}`，前端据此提示“更新了什么 / 无更新”；失败时旧快照保留。

## 约定

- Controller 只读 `config/`（Node 是唯一写者），只写 `data/` 与 `plugin/<id>/logs/`。
- adapter 之间不互相调用；组合编排只在 Controller 里做（后续实现）。
- 孤儿进程防护：Controller 启动时传 `--parent-pid`，adapter 每 2s 检查父进程，父死即退。

## 未实现

- 异步任务 / 取消（任务取消的设计待定，界面暂不提供入口）

## 上传

`POST /api/backend/adapters/{id}/upload`，body：`{"filename": "a.png", "data_base64": "...", "path": "input"}`。
把界面选中的文件写进工作区（`path` 为相对目录，默认根目录），重名自动加 `-1`，
上限取 `config/platform.json` 的 `attachmentMaxMb`。返回 `{ok, name, path, absPath, size, usageBytes}`，
`path` 供界面展示，`absPath` 直接作为 Skill 参数使用（执行一律传绝对路径）。

## 组合 Skill

`POST /api/backend/skills/{id}/composite`，body：`{"params": {...}, "skillMap": {"<画布skill.id>": "<skill.key>"}}`。
后端读 `config/skills/{id}.json`，按 `steps` 顺序调用各单点 Skill，绑定 `$input.*` / `$steps.<步骤>.data.*` / 字面量，
返回映射后的 `data`；任一步失败即整体失败并带步骤编号。
每次组合调用只落一条组合任务（`type: composite`），`steps` 记录链路与子任务 id，失败也写。
接口失败时仍返回 200，用 `envelope.success` / `envelope.error` 表达结果。

组合没有 Adapter，但有独立工作区 `plugin/_composite/<skill-id>/workspace/{input,output,logs}`：

| 接口 | 说明 |
|---|---|
| `GET /api/backend/composites/{id}/workspace?path=` | 列目录（含占用大小与预览上限） |
| `GET /api/backend/composites/{id}/workspace-file?path=` | 读单个文件 |
| `POST /api/backend/composites/{id}/workspace-delete` | body `{"paths": [...]}`，删除 |
| `POST /api/backend/composites/{id}/upload` | 同 Adapter 上传 |
| `POST /api/backend/composites/{id}/workspace-purge` | 删除整个组合工作区（删除 Skill 时调用） |