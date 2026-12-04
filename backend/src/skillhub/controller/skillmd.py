"""Skill 元数据 → SKILL.md。

与前端 `src/lib/skillMd.ts` 保持同一套版式：元数据是唯一可信源，
Markdown 只是产物，不允许反向维护。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

_TYPE_LABEL = {
    "string": "string",
    "number": "number",
    "boolean": "boolean",
    "object": "object",
    "array": "array",
    "file": "string (工作区文件路径)",
    "image": "string (工作区图片路径)",
}


def _param_table(skill: dict) -> str:
    params = skill.get("parameters") or []
    if not params:
        return "_该 Skill 没有输入参数。_"
    rows = []
    for p in params:
        default = p.get("default")
        default_text = "—" if default in (None, "") else f"`{default}`"
        rows.append(
            "| `{name}` | {type} | {required} | {default} | {desc} |".format(
                name=p.get("name", ""),
                type=_TYPE_LABEL.get(str(p.get("type")), str(p.get("type"))),
                required="是" if p.get("required") else "否",
                default=default_text,
                desc=p.get("description") or "",
            )
        )
    return "\n".join(
        ["| 参数 | 类型 | 必填 | 默认值 | 说明 |", "| --- | --- | --- | --- | --- |", *rows]
    )


def _output_table(skill: dict) -> str:
    returns = skill.get("returns") or []
    if not returns:
        return "_该 Skill 没有声明输出。_"
    rows = [
        "| `{name}` | {type} | {desc} |".format(
            name=r.get("name", ""),
            type=_TYPE_LABEL.get(str(r.get("type")), str(r.get("type"))),
            desc=r.get("description") or "",
        )
        for r in returns
    ]
    return "\n".join(["| 输出 | 类型 | 说明 |", "| --- | --- | --- |", *rows])


def _request_example(skill: dict) -> dict:
    example: dict[str, Any] = {}
    for p in skill.get("parameters") or []:
        name = p.get("name")
        if not name:
            continue
        default = p.get("default")
        ptype = str(p.get("type") or "string")
        if default not in (None, ""):
            if ptype == "number":
                try:
                    example[name] = float(default)
                except (TypeError, ValueError):
                    example[name] = default
            elif ptype == "boolean":
                example[name] = str(default).lower() == "true"
            else:
                example[name] = default
        elif ptype in ("file", "image"):
            example[name] = f"<{('图片' if ptype == 'image' else '文件')}路径>"
        elif ptype == "number":
            example[name] = 0
        elif ptype == "boolean":
            example[name] = False
        else:
            example[name] = "<文本>"
    return example


def build_skill_md(
    skill: dict,
    adapter: dict,
    environment: dict | None = None,
    generated_at: datetime | None = None,
    workspace_root: str = "",
) -> str:
    generated_at = generated_at or datetime.now().astimezone()
    execution = skill.get("execution") or {}
    examples = skill.get("examples") or []
    example_block = ""
    if examples:
        first = examples[0]
        example_block = (
            f"## 示例\n\n{first.get('title') or '调用示例'}\n\n"
            f"```json\n{json.dumps(first.get('params') or {}, ensure_ascii=False, indent=2)}\n```"
        )

    workspace_section = ""
    if workspace_root:
        workspace_section = f"""
## 工作区

- 输入目录：`{workspace_root}/input/{{request_id}}/`
- 输出目录：`{workspace_root}/output/{{request_id}}/`
- 资源以 request_id 分目录，避免并发冲突
- 路径必须位于工作区内，SkillHub 会校验
"""

    return f"""# {skill.get('name') or skill.get('id')}

> ⚠️ 本文件由 SkillHub 根据 Skill 元数据自动生成，请勿手动编辑。
> 生成时间：{generated_at.isoformat(timespec='seconds')}
> 类型：单点 Skill（由 Adapter 实现）

## 能力说明

{skill.get('description') or ''}

## 归属

| 项 | 值 |
| --- | --- |
| Skill ID | `{skill.get('id')}` |
| 所属 Adapter | {adapter.get('name')}（`{adapter.get('id')}`） |
| 分类 | {skill.get('category') or '—'} |
| 版本 | {skill.get('version') or '1.0.0'} |
| 执行模式 | {'异步任务（返回 task_id）' if execution.get('mode') == 'async' else '同步调用（直接返回结果）'} |
| 超时 | {execution.get('timeout_seconds') or 120}s |
| 最大并发 | {execution.get('max_concurrency') or 1} |
| 运行环境 | {f"{environment.get('name')}（Python {environment.get('pythonVersion')}）" if environment else '由 Adapter 的接入配置决定'} |

## 参数

{_param_table(skill)}

## 返回值

{_output_table(skill)}

{workspace_section}
## 调用方式

```http
POST /v1/skills/{skill.get('id')}/execute
Content-Type: application/json
```

请求体：

```json
{{
  "request_id": "req_20261202_0001",
  "params": {json.dumps(_request_example(skill), ensure_ascii=False, indent=2)}
}}
```

{example_block}

## 约束

- 参数会在 Adapter 端按 Schema 再次校验，Markdown 描述不具备校验效力。
- 失败时返回标准错误对象（`INVALID_INPUT` / `RUNTIME_NOT_READY` / `EXECUTION_TIMEOUT` 等），不返回堆栈。
"""