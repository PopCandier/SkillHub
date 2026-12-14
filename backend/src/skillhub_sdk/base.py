"""Adapter 基类：adapter 作者只需要实现这几个方法。

生命周期（由 SDK runner 驱动）：
    initialize → list_skills → execute* → shutdown
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any


class BaseAdapter(ABC):
    """所有 Adapter 的基类。

    `id` 必须与 manifest.json 的 id 一致；其余元数据由 manifest 提供。
    """

    id: str = ""

    def __init__(self, manifest: dict[str, Any] | None = None) -> None:
        self.manifest: dict[str, Any] = manifest or {}
        self.id = str(self.manifest.get("id") or self.id)
        self.config: dict[str, Any] = dict(self.manifest.get("config") or {})
        self._runtime_state = "warming"
        self._runtime_message = ""
        self._created_at = time.monotonic()

    # ───────────── 运行时状态（给 /v1/health 用） ─────────────

    @property
    def runtime_state(self) -> str:
        """warming | ready | error"""
        return self._runtime_state

    @property
    def runtime_message(self) -> str:
        return self._runtime_message

    def mark_runtime_ready(self, message: str = "") -> None:
        self._runtime_state = "ready"
        self._runtime_message = message

    def mark_runtime_error(self, message: str) -> None:
        self._runtime_state = "error"
        self._runtime_message = message

    @property
    def uptime_seconds(self) -> float:
        return round(time.monotonic() - self._created_at, 1)

    # ───────────── 需要 adapter 实现 ─────────────

    @abstractmethod
    async def initialize(self, config: dict[str, Any]) -> None:
        """加载配置、准备引擎。可以在这里阻塞（不阻塞 HTTP 端口就绪），
        失败时请 mark_runtime_error 并抛出异常。"""

    @abstractmethod
    async def list_skills(self) -> list[dict[str, Any]]:
        """返回 Skill 元数据清单（唯一可信源，SKILL.md 由它生成）。"""

    async def validate(self, skill_id: str, params: dict[str, Any]) -> None:
        """业务层校验（SDK 已做过 schema 校验）。不通过请抛 SkillError。"""
        return None

    @abstractmethod
    async def execute(
        self,
        skill_id: str,
        params: dict[str, Any],
        request_id: str,
        ctx: Any = None,
    ) -> dict[str, Any]:
        """执行 Skill，返回统一 data 对象；错误请抛 SkillError。

        ctx 是本次执行的临时上下文（见 skillhub_sdk.context.SkillContext），
        用于检查取消标记、读已完成步骤结果；不需要时可以忽略。
        """

    async def call_hook(self, skill_id: str, kind: str, ctx: Any) -> None:
        """执行 skill 注册的生命周期回调（on_complete / on_cancel / on_error）。"""
        return None

    def list_callbacks(self, skill_id: str) -> list[str]:
        """该 skill 已实现的生命周期回调种类，供界面展示（默认没有）。"""
        return []

    async def health_check(self) -> dict[str, Any]:
        """轻量健康信息，不得触发昂贵推理。"""
        return {}

    async def shutdown(self) -> None:
        """释放资源。可安全重复调用。"""
        return None