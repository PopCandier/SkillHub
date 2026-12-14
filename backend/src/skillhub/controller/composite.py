"""组合 Skill 执行器：按 steps 顺序调用多个单点 Skill，绑定 $input / $steps。

绑定表达式只有三种：
    字面量            "ch" / 1080
    组合入参          $input.image_path
    前序步骤输出      $steps.s0.data.text
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .manager import Manager, ManagerError

INPUT_PREFIX = "$input."
STEP_PREFIX = "$steps."


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class BindingError(ManagerError):
    """绑定表达式不合法或引用不存在。"""


class CompositeCancelled(ManagerError):
    """组合任务被取消：当前步骤结束后不再继续。"""


def parse_binding(value: Any) -> dict:
    raw = str(value or "")
    if raw.startswith(INPUT_PREFIX):
        return {"kind": "input", "ref": raw[len(INPUT_PREFIX):], "raw": raw}
    if raw.startswith(STEP_PREFIX):
        rest = raw[len(STEP_PREFIX):]
        parts = rest.split(".")
        if len(parts) >= 3 and parts[1] == "data":
            return {"kind": "step", "step_id": parts[0], "field": ".".join(parts[2:]), "raw": raw}
        raise BindingError(f"绑定格式不合法：{raw}（应为 $steps.<步骤>.data.<字段>）")
    return {"kind": "literal", "value": raw, "raw": raw}


def resolve_binding(binding: dict, inputs: dict, step_outputs: dict) -> Any:
    kind = binding["kind"]
    if kind == "literal":
        return binding["value"]
    if kind == "input":
        ref = binding["ref"]
        if ref not in inputs:
            raise BindingError(f"$input.{ref} 不存在（组合入参里没有这个字段）")
        return inputs[ref]

    data = step_outputs.get(binding["step_id"])
    if data is None:
        raise BindingError(f"引用了不存在的步骤 {binding['step_id']}")
    node: Any = data
    for part in binding["field"].split("."):
        if not isinstance(node, dict) or part not in node:
            raise BindingError(f"步骤 {binding['step_id']} 的输出里没有字段 {binding['field']}")
        node = node[part]
    return node


def run_composite(
    manager: Manager,
    skill: dict,
    params: dict,
    request_id: str,
    skill_map: dict[str, str] | None = None,
    trace: list[dict] | None = None,
    results: list[dict] | None = None,
    on_step: Any = None,
    should_stop: Any = None,
) -> dict:
    """执行组合 Skill，返回映射后的 data；任一步失败即整体失败。

    skill_map：前端 skill.id → skill.key 的映射（画布里存的是前端 id）。
    trace：逐步追加的轨迹（步骤 id / skill / 子任务 id / 状态 / 耗时），
    失败时也会保留已完成的部分，供组合任务记录使用。
    results：逐步累积的返回值 [{step, skill, data}]，作为 ctx.res 传给后续步骤与回调。
    on_step：每步结束后回调（用于把 running 状态及时落盘）。
    """
    trace = trace if trace is not None else []
    results = results if results is not None else []
    inputs = dict(params or {})
    # 补默认值：组合 skill 的参数定义里有 defaultValue 的，inputs 没传就补上
    for p in (skill.get("parameters") or []):
        pname = str(p.get("name") or "")
        if pname and pname not in inputs and p.get("defaultValue") is not None:
            inputs[pname] = p["defaultValue"]
    step_outputs: dict[str, dict] = {}
    skill_map = skill_map or {}

    steps = skill.get("steps") or []
    if not steps:
        raise ManagerError("组合 Skill 没有定义任何步骤")

    for idx, step in enumerate(steps):
        # 组合被取消：当前步骤已经结束，不再启动下一步
        if should_stop is not None and should_stop():
            raise CompositeCancelled("组合任务已取消")

        step_id = str(step.get("id") or f"s{idx}")
        raw_skill = str(step.get("skillId") or "")
        # skillId 可能是 "adapterId__skillKey"（前端 id 格式）或纯 skillKey
        if "__" in raw_skill:
            parts = raw_skill.split("__", 1)
            step_adapter_id = parts[0]
            skill_key = parts[1]
        else:
            step_adapter_id = ""
            skill_key = skill_map.get(raw_skill, raw_skill)

        entry: dict = {
            "id": step_id,
            "skillId": skill_key or raw_skill,
            "taskId": "",
            "status": "running",
            "startedAt": _now(),
            "finishedAt": None,
            "durationMs": None,
            "error": None,
        }
        trace.append(entry)

        def fail(message: str, error: Exception | None = None) -> None:
            entry["status"] = "failed"
            entry["finishedAt"] = _now()
            entry["error"] = message
            if error is not None:
                raise ManagerError(message) from error
            raise ManagerError(message)

        if not skill_key:
            fail(f"第 {idx + 1} 步没有指定 Skill")

        adapter_id = step_adapter_id or manager.adapter_for_skill(skill_key)
        if not adapter_id:
            fail(f"第 {idx + 1} 步的 Skill {skill_key} 没有对应的 Adapter（请先刷新插件实现）")

        bound: dict[str, Any] = {}
        for name, expr in (step.get("bindings") or {}).items():
            try:
                bound[name] = resolve_binding(parse_binding(expr), inputs, step_outputs)
            except BindingError as exc:
                fail(f"第 {idx + 1} 步（{skill_key}）参数 {name} 绑定失败：{exc}", exc)

        # 组合内步骤一律同步执行（链路需要上一步结果），并把已完成的返回值作为 ctx 传入
        result = manager.invoke(
            adapter_id,
            skill_key,
            bound,
            ctx={"composite": True, "res": list(results)},
        )
        child = result.get("task") or {}
        entry["taskId"] = str(child.get("id") or "")
        entry["durationMs"] = child.get("durationMs")
        entry["finishedAt"] = child.get("finishedAt")

        envelope = result.get("envelope") or {}
        if not envelope.get("success"):
            error = envelope.get("error") or {}
            entry["status"] = "failed"
            entry["error"] = (
                f"第 {idx + 1} 步（{skill_key}）执行失败："
                f"{error.get('code')} {error.get('message') or ''}"
            ).strip()
            if on_step is not None:
                on_step(trace)
            raise ManagerError(entry["error"])

        entry["status"] = "success"
        data = envelope.get("data")
        step_outputs[step_id] = data if isinstance(data, dict) else {}
        results.append({"step": step_id, "skill": skill_key, "data": data})
        inputs.update(step_outputs[step_id])
        if on_step is not None:
            on_step(trace)

    out: dict[str, Any] = {}
    returns = skill.get("returns") or []
    if not returns:
        raise ManagerError("组合 Skill 没有定义返回字段")
    for ret in returns:
        name = str(ret.get("name") or "")
        if not name:
            continue
        try:
            out[name] = resolve_binding(parse_binding(ret.get("from")), inputs, step_outputs)
        except BindingError as exc:
            raise ManagerError(f"返回字段 {name} 绑定失败：{exc}") from exc

    return out