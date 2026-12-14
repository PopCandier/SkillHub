"""Skill 执行上下文（ctx）。

一次执行内有效：创建于任务开始，销毁于任务结束，不落盘、不放进返回值。
用途是给 skill / 回调提供一个临时便签，以及查询本次执行的环境信息。

字段：
    request_id   本次请求 id（= 任务 id）
    res          已完成步骤的返回值列表（组合编排时由平台累积）
    vars         开发者自己的便签，随便塞

方法：
    set / get        读写 vars
    result(step)     按步骤 id 取 res 里的一条
    is_composite()   当前是否由组合编排触发
    check_cancelled() 检查取消标记，被取消时抛 Cancelled
    cancelled        只读属性，返回 bool
"""
from __future__ import annotations

import threading
from typing import Any


class Cancelled(RuntimeError):
    """任务被平台取消（协作取消）。"""

    def __init__(self, message: str = "任务已取消") -> None:
        super().__init__(message)
        self.code = "TASK_CANCELLED"


class SkillContext:
    def __init__(self, request_id: str = "", composite: bool = False) -> None:
        self.request_id = request_id
        self._composite = bool(composite)
        self._res: list[dict] = []
        self._vars: dict[str, Any] = {}
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    # ── 结果 ──────────────────────────────

    @property
    def res(self) -> list[dict]:
        """已完成步骤的返回：[{step, skill, data}, ...]"""
        with self._lock:
            return list(self._res)

    def add_result(self, step: str, skill: str, data: Any) -> None:
        with self._lock:
            self._res.append({"step": step, "skill": skill, "data": data})

    def result(self, step: str, default: Any = None) -> Any:
        """按步骤 id 取返回数据。"""
        for item in self.res:
            if item.get("step") == step:
                return item.get("data")
        return default

    # ── 便签 ──────────────────────────────

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._vars[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._vars.get(key, default)

    def unset(self, key: str) -> None:
        with self._lock:
            self._vars.pop(key, None)

    # ── 环境 ──────────────────────────────

    def is_composite(self) -> bool:
        """True 表示当前 ctx 来自组合编排，不是单点 skill 执行。"""
        return self._composite

    # ── 取消 ──────────────────────────────

    def cancel(self) -> None:
        """由平台调用：置取消标记。"""
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check_cancelled(self) -> None:
        """在长循环里调用；被取消时抛 Cancelled，让函数尽快退出。"""
        if self._cancel.is_set():
            raise Cancelled()


__all__ = ["Cancelled", "SkillContext"]
