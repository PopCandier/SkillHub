---
title: 编写 Adapter
createTime: 2026/12/15 10:20:55
permalink: /guide/adapter/
---

# 编写 Adapter

一个 Adapter 就是一个 `adapter.py`。这篇讲清楚它能写什么。

## 最小结构

```python
from skillhub_sdk import profile, skill


@profile(name="my-adapter", description="示例", version="1.0.0", runtime="embedded")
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

`@profile` 由平台维护，用来在「未绑定环境」时也能展示信息；其余部分都是你的。

## 参数怎么定义

参数列表直接从函数签名推导，说明写在 docstring 里：

```python
@skill(name="图片文字识别", description="识别图片中的文字")
def ocr(image_path: ImagePath, lang: str = "ch", verbose: bool = False) -> dict:
    """识别本地图片中的文字。

    :param image_path: 待识别的图片路径
    :param lang: 语言提示
    :param verbose: 是否返回逐块结果
    """
    ...
```

特殊类型标注意义：

| 注解 | 平台显示为 | 用途 |
| --- | --- | --- |
| `ImagePath` | `image` | 图片文件，界面提供文件选择 |
| `FilePath` | `file` | 任意文件 |
| 普通 `str` / `int` / `bool` | 对应类型 | 普通参数 |

参数名和类型都会写进 SKILL.md，Agent 看到的就是这些。

## 返回值

必须返回 `dict`，键名建议在 `returns` 里声明，Agent 才知道能拿到什么：

```python
@skill(
    name="统计字数",
    returns=[
        {"name": "count", "type": "number", "desc": "字符数"},
        {"name": "words", "type": "array", "desc": "分词结果"},
    ],
)
def count_text(text: str) -> dict:
    return {"count": len(text), "words": text.split()}
```

## 生命周期钩子

```python
from skillhub_sdk import startup, shutdown, health


@startup
def load_model():
    """进程启动时执行一次：加载模型、检查依赖。"""
    global engine
    engine = load_my_model()


@health
def check():
    """健康检查：返回 bool 或 dict，不要跑推理。"""
    return {"ok": engine is not None}


@shutdown
def cleanup():
    """进程退出前执行一次。"""
    engine.close()
```

`@startup` 抛异常会让 Adapter 进入 error 状态，日志里能看到原因。

## 上下文 ctx

函数声明 `ctx` 参数就会自动注入，用来检查取消、读组合链路的结果：

```python
@skill(description="长任务", mode="async", cancellable=True)
def long_task(seconds: int = 30, ctx=None) -> dict:
    for _ in range(seconds * 10):
        time.sleep(0.1)
        ctx.check_cancelled()      # 被取消时抛 Cancelled，立即退出
    return {"done": True}
```

`ctx` 不会出现在 Agent 可见的参数表里。

| 成员 | 说明 |
| --- | --- |
| `ctx.res` | 已完成步骤的返回（组合编排时由平台累积） |
| `ctx.set` / `ctx.get` | 本次执行的临时便签 |
| `ctx.is_composite()` | 是否由组合触发 |
| `ctx.check_cancelled()` | 取消检查点 |

## 工作区

每个 Adapter 有独立工作区 `plugin/<id>/workspace/`：

```text
workspace/
├── input/<request_id>/     # 本次请求的输入文件
├── output/<request_id>/    # 本次请求的产物
└── logs/
```

用 SDK 提供的辅助函数，不要自己拼路径：

```python
from skillhub_sdk import workspace


@skill(description="生成卡片")
def make_card(text: str, request_id: str = "") -> dict:
    out = workspace.new_output(request_id, "card.png")
    render(text, out)
    return {"path": str(out)}


@skill(description="处理输入图片")
def process(image_path: ImagePath) -> dict:
    data = workspace.read_input(image_path)
    ...
```

::: warning 路径约定
传给 Skill 的文件参数是**绝对路径**。Skill 和平台在同一台机器、同一用户下运行，可以直接访问任意路径。
:::

## 调用外部 HTTP

不想写 `requests` 时，让平台代发：

```python
@skill(
    name="查询天气",
    params={"city": "string"},
    returns=[{"name": "weather", "type": "string"}],
    http={
        "method": "GET",
        "url": "https://restapi.amap.com/v3/weather/weatherInfo",
        "query": {"key": "${env:AMAP_KEY}", "city": "{city}", "extensions": "base"},
        "result": {"weather": "lives.0.weather"},
    },
)
def city_weather(city: str):
    ...
```

需要加工响应时声明 `response` 参数，此时函数返回什么就是什么：

```python
@skill(name="查询天气", params={"city": "string"},
       http={"method": "GET", "url": "https://restapi.amap.com/v3/weather/weatherInfo",
             "query": {"key": "${env:AMAP_KEY}", "city": "{city}"}})
def city_weather(city: str, response: dict):
    live = response["lives"][0]
    return {"weather": live["weather"], "temp": live["temperature"]}
```

凭据用 `${env:变量名}` 读环境变量，缺失时直接报错而不是静默传空。

## 调用本地命令行

```python
@skill(description="本地 OCR")
def run_ocr(image: ImagePath) -> dict:
    from skillhub_sdk import script

    result = script.run(
        ["tesseract", "{image}", "stdout"],
        params={"image": image},
        parse="text",
        timeout=60,
    )
    return {"text": result["stdout"].strip()}
```

`script.run` 负责占位符替换、编码兜底、超时与退出码检查。默认工作目录是 Adapter 的工作区根目录。

## 异步与回调

耗时长的能力建议写成异步：

```python
from skillhub_sdk import on_complete, on_cancel


@skill(description="批量处理", mode="async", cancellable=True)
def batch(files: list, ctx=None) -> dict:
    results = []
    for f in files:
        ctx.check_cancelled()
        results.append(process(f))
    return {"results": results}


@on_complete("batch")
def done(ctx):
    print("完成：", ctx.request_id, len(ctx.res))
```

- `mode="async"`：调用立即返回任务 ID，后台执行
- `cancellable=True`：声明实现了取消检查点
- 回调可以挂多个，按定义顺序串行；任一失败即终止后续，但不影响任务结果

::: tip 运行时默认是同步
只有写了 `mode="async"` 的 Skill 才异步。异步仅对 Embedded / Local Script 生效，其它接入方式平台管不到进程。
:::

## 调试建议

| 现象 | 先看哪 |
| --- | --- |
| 启动失败 | Adapter 详情 → 运行日志，通常是依赖没装或解释器不对 |
| 调用报错 | 任务详情 → 错误信息与执行日志，里面有真实异常 |
| 参数没生效 | 刷新后看 Skill 参数列表，确认 `@skill` 已被解析 |
| 找不到模块 | 确认 Environment 的解释器里装了这个包 |
